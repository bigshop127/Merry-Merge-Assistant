"""看畫面：認是哪一個畫面、認棋盤上的每一顆球、認目前／下一顆是哪一種。只用 numpy＋PIL。

座標一律是 1280×720 的遊戲畫面（adb_io.AdbDevice.screenshot() 已經縮好）。

認球的方法（不受球滾動旋轉影響）：
  每一階的球大小固定、泡泡顏色不同。對每一階，用「該階半徑的圓盤平均色＋外環平均色」（6 個數字）
  跟該階的標準色比距離；距離小的地方就是一顆那一階的球。挑的時候由最像的開始，重疊的丟掉。
  2026-12-14 實機 5 局量的：同一種球距離大多 < 5，沒有認錯。
"""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

# ---------------------------------------------------------------- 遊戲常數（1280×720）
BOARD = (338, 28, 944, 684)        # 棋盤內框 x0, y0, x1, y1
FLOOR = 682                        # 棋盤底
WARN_LINE = 128                    # 頂端金色警戒線
CUR_SLOT = (640, 80)               # 目前要放的球（固定在頂端中間）
NEXT_SLOT = (1135, 261)            # 右邊「下一個」預覽（大小跟實際一樣）
CUR_CLIP = (34, 126)               # 目前的球大顆時會被上框切掉，只看這段 y 的像素

# 合成鏈：名稱（中/英）、半徑、標準色（圓盤平均 RGB＋外環平均 RGB）
TIERS: List[Tuple[str, str]] = [
    ("聖誕帽", "Santa hat"), ("襪子", "Stocking"), ("鈴鐺", "Bell"), ("拐杖糖", "Candy cane"),
    ("雪人", "Snowman"), ("木馬", "Rocking horse"), ("花圈", "Wreath"), ("雪花餅乾", "Snowflake cookie"),
    ("薑餅人", "Gingerbread man"),
]
RADIUS = [37, 43, 50, 57, 63, 70, 78, 84, 90]
COLORS = np.array([
    [110.4, 129.3, 96.0, 51.2, 142.4, 83.2],
    [145.9, 133.5, 134.6, 104.0, 151.8, 152.1],
    [166.9, 66.7, 106.0, 127.9, 45.8, 128.6],
    [199.6, 175.9, 85.0, 199.1, 168.6, 73.0],
    [133.6, 177.0, 129.0, 96.0, 158.4, 98.0],
    [93.0, 137.0, 152.0, 65.0, 119.0, 141.0],
    [142.0, 84.6, 102.1, 161.3, 85.7, 143.5],
    [207.7, 139.2, 91.4, 183.7, 87.6, 42.1],
    [204.3, 90.3, 60.5, 183.4, 67.9, 59.9],
])
DROPPABLE = 5                      # 只會出前 5 階（帽子～雪人）

BALL_MAX_DIST = 28.0               # 棋盤上的球：距離超過這個不算
SLOT_MAX_DIST = 20.0               # 目前／下一顆：距離超過這個＝還沒出來（出球冷卻中）

SCALE = 0.5                        # 認球時把棋盤縮半，速度快 4 倍，準度夠


def tier_name(t: int, lang: str = "zh") -> str:
    if 0 <= t < len(TIERS):
        return TIERS[t][1 if lang == "en" else 0]
    return "?"


@dataclass
class Ball:
    tier: int
    x: float
    y: float
    r: float
    dist: float


# ---------------------------------------------------------------- 畫面辨識
def _res_dir() -> str:
    return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))


# 名稱 → (x0, y0, x1, y1)；樣板圖在 templates\<名稱>.png
SCREEN_REGIONS: Dict[str, Tuple[int, int, int, int]] = {
    "menu_title": (570, 25, 735, 65),        # 活動主畫面標題「趣味合合樂」
    "menu_challenge": (205, 572, 365, 598),  # 左邊「挑戰模式」字樣（下面的最高分會變，不比）
    "play_next": (1080, 105, 1180, 135),     # 遊戲中右上「下一個」
    "result_title": (575, 135, 735, 180),    # 結算「挑戰成功」
    "confirm_text": (555, 318, 725, 350),    # 「是否要重開一局？」
    "no_energy_text": (520, 318, 760, 350),  # 無限模式「當前能量不足，無法遊玩！」
    "line_text": (470, 318, 810, 352),       # 無限模式「物品堆疊超過警戒線，本局結束！」提示框（取消／確定）
    "end_timeout": (455, 245, 850, 285),     # 「計時結束，恭喜你完成本次挑戰！」
    "end_line": (455, 245, 850, 285),        # 「到達警戒線，遊戲結束！」
}
DIALOG_TOL = 12.0                  # 藍色對話框（同畫面 0、兩種框彼此 26）
SCREEN_TOL = 25.0                  # 平均每像素差；實測同畫面 0–6（JPEG 放大後 17）、不同畫面 ≥ 35

# 遊戲語言：每個樣板可以有好幾種語言版本（templates\<名稱>.png＝繁中、templates\en\<名稱>.png＝英文），
# 比對時取最像的那一份，所以同一個輔助器兩種語言的遊戲都認得。
# templates\ld\＝雷電抓的繁中：雷電 1600×900 縮成 1280×720 後，中文字排得比 BlueStacks 窄一點，
# 用 BlueStacks 的樣板會差到 25～31（門檻 25）；12/17 實測。只放對不上的那幾張，其他沿用。
TEMPLATE_LANGS = ("", "en", "ld")
_templates: Dict[str, List[np.ndarray]] = {}


def _template(name: str) -> List[np.ndarray]:
    if name not in _templates:
        found = []
        for lang in TEMPLATE_LANGS:
            path = os.path.join(_res_dir(), "templates", lang, name + ".png")
            if os.path.exists(path):
                found.append(np.asarray(Image.open(path).convert("RGB")).astype(np.float32))
        if not found:
            raise FileNotFoundError(f"templates/{name}.png")
        _templates[name] = found
    return _templates[name]


# 圈選畫面模式：手拉的框可能歪幾個像素，樣板比對要容許一點位移（歪 3 像素差異就會從 0 衝到 27，超過門檻）。
# ADB 畫面一定對得準，維持 0（不多花時間）；app 切到圈選模式時設成 SHIFT_SEARCH_PX。
SHIFT_SEARCH_PX = 5
shift_tolerance = 0


def region_diff(img: np.ndarray, name: str) -> float:
    x0, y0, x1, y1 = SCREEN_REGIONS[name]
    crop = img[y0:y1, x0:x1].astype(np.float32)
    best = min(float(np.abs(crop - t).mean()) for t in _template(name))
    r = shift_tolerance
    if r <= 0 or best < SCREEN_TOL / 2:
        return best
    # 先 2 像素一步粗找，再在最好的位置旁邊逐像素細找
    H, W = img.shape[:2]

    def at(dx: int, dy: int) -> float:
        if x0 + dx < 0 or y0 + dy < 0 or x1 + dx > W or y1 + dy > H:
            return float("inf")
        c = img[y0 + dy:y1 + dy, x0 + dx:x1 + dx].astype(np.float32)
        return min(float(np.abs(c - t).mean()) for t in _template(name))
    cand = [(at(dx, dy), dx, dy) for dx in range(-r, r + 1, 2) for dy in range(-r, r + 1, 2)]
    _, bx, by = min(cand)
    fine = min(at(bx + dx, by + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
    return min(best, fine, min(c[0] for c in cand))


# 活動主畫面右邊「無限模式」按鈕：解鎖＝黃色、沒解鎖＝灰色（挑戰模式要先拿到 3000 分）。
# 看顏色不看字，所以不分語言。12/15 實測飽和度：黃 153、灰 2.6。
ENDLESS_BTN = (690, 575, 845, 620)
LOCKED_MAX_SAT = 40.0


def endless_locked(img: np.ndarray) -> bool:
    x0, y0, x1, y1 = ENDLESS_BTN
    c = img[y0:y1, x0:x1].astype(np.int16)
    return float((c.max(axis=2) - c.min(axis=2)).mean()) < LOCKED_MAX_SAT


# 棋盤是哪個模式（12/17 雷電實測）：無限模式棋盤右上角有黃色「存檔／Save」鈕，挑戰模式那裡是暗紅色背景。
# 看顏色不看字，所以不分語言。實測飽和度：無限 152（RGB 241,201,89）、挑戰 19（28,13,10）。
SAVE_BTN = (1015, 38, 1100, 64)
SAVE_MIN_SAT = 80.0
CHALLENGE_MAX_SAT = 45.0
CHALLENGE_MIN_LEVEL = 8.0          # 太黑＝這塊被遮住／沒畫面，看不出來


def board_mode(img: np.ndarray) -> Optional[str]:
    """遊戲中的棋盤是哪個模式：'endless'／'challenge'／None（看不出來，例如那塊被擋住）。"""
    x0, y0, x1, y1 = SAVE_BTN
    c = img[y0:y1, x0:x1].astype(np.int16)
    sat = float((c.max(axis=2) - c.min(axis=2)).mean())
    mean = c.mean(axis=(0, 1))
    if sat >= SAVE_MIN_SAT and mean[0] > 180 and mean[1] > 150:
        return "endless"
    if sat <= CHALLENGE_MAX_SAT and float(mean.mean()) >= CHALLENGE_MIN_LEVEL:
        return "challenge"
    return None


# 藍色對話框、底下左藍右紅兩顆鈕：「Progress saved. Leave?／離開遊戲」框（也包括「是否要重開一局？」，
# 但那個已經先被文字樣板認成 confirm）。只看顏色，所以不分語言。12/17 實測：左 (98,167,219)、右 (202,81,81)、底 (52,116,174)。
DIALOG_LEFT_BTN = (430, 492, 570, 514)
DIALOG_RIGHT_BTN = (710, 492, 850, 514)
DIALOG_BODY = (420, 300, 860, 400)


def two_button_dialog(img: np.ndarray) -> bool:
    def mc(box):
        x0, y0, x1, y1 = box
        return img[y0:y1, x0:x1].reshape(-1, 3).astype(np.float32).mean(axis=0)
    left, right, body = mc(DIALOG_LEFT_BTN), mc(DIALOG_RIGHT_BTN), mc(DIALOG_BODY)
    blue = lambda c, lo: c[2] > lo and c[2] > c[0] + 60          # noqa: E731
    red = right[0] > 170 and right[0] > right[1] + 70 and right[0] > right[2] + 70
    return bool(red and blue(left, 180) and blue(body, 140))


def screen_state(img: np.ndarray) -> str:
    """'menu'（活動主畫面）／'playing'（遊戲中）／'result'（結算）／'confirm'（是否要重開一局）／
    'no_energy'（無限模式「能量不足」框）／'line_dialog'（無限模式「超過警戒線，本局結束」框）／'unknown'"""
    # 兩種藍色對話框外框一樣、只差那行字（彼此差 26–27），所以用較嚴的門檻、取比較像的那個
    ne, cf = region_diff(img, "no_energy_text"), region_diff(img, "confirm_text")
    ln = region_diff(img, "line_text")
    if ln < DIALOG_TOL and ln < min(ne, cf):
        return "line_dialog"
    if min(ne, cf) < DIALOG_TOL:
        return "no_energy" if ne <= cf else "confirm"
    if region_diff(img, "result_title") < SCREEN_TOL:
        return "result"
    if region_diff(img, "play_next") < SCREEN_TOL:
        return "playing"
    if region_diff(img, "menu_title") < SCREEN_TOL and region_diff(img, "menu_challenge") < SCREEN_TOL:
        return "menu"
    return "unknown"


def end_reason(img: np.ndarray) -> str:
    """結算畫面是哪一種結束：'timeout'（5 分鐘到）／'line'（到達警戒線）／'?'"""
    a, b = region_diff(img, "end_timeout"), region_diff(img, "end_line")
    if min(a, b) > SCREEN_TOL:
        return "?"
    return "timeout" if a <= b else "line"


# ---------------------------------------------------------------- 認球
def _disk(r: float, inner: float = 0.0) -> np.ndarray:
    R = int(np.ceil(r))
    y, x = np.mgrid[-R:R + 1, -R:R + 1]
    d = np.hypot(x, y)
    k = ((d <= r) & (d >= inner * r)).astype(np.float64)
    return k / k.sum()


def _fft_size(n: int) -> int:
    """>= n 的最小「只含 2、3、5 因數」的數（FFT 在這種長度最快）。"""
    while True:
        m = n
        for f in (2, 3, 5):
            while m % f == 0:
                m //= f
        if m == 1:
            return n
        n += 1


def _min_filter(d: np.ndarray, p: int) -> np.ndarray:
    """(2p+1)×(2p+1) 鄰域最小值（邊緣用最近的值補）。先橫後直分兩次做，結果跟一次取整個方塊一樣，快 10 倍以上。"""
    padded = np.pad(d, p, mode="edge")
    H, W = d.shape
    rows = padded[:, 0:W]
    for i in range(1, 2 * p + 1):
        rows = np.minimum(rows, padded[:, i:i + W])
    out = rows[0:H]
    for i in range(1, 2 * p + 1):
        out = np.minimum(out, rows[i:i + H])
    return out


class BallDetector:
    """棋盤大小固定，所以每一階的圓盤／外環卷積核的 FFT 只算一次。一張圖約 0.2 秒（12/16 加速前 0.55 秒；電腦滿載時 1.3 秒→約 0.4 秒）。"""

    def __init__(self) -> None:
        x0, y0, x1, y1 = BOARD
        self.W = int((x1 - x0) * SCALE)
        self.H = int((y1 - y0) * SCALE)
        self.pad = int(np.ceil(max(RADIUS) * SCALE)) + 1
        # FFT 尺寸取「只含 2、3、5 因數」的長度：原本 421×396 的 421 是質數，FFT 特別慢（12/16 實測慢約 35%）
        self.shape = (_fft_size(self.H + 2 * self.pad + 1), _fft_size(self.W + 2 * self.pad + 1))
        self.kernels = []
        for r in RADIUS:
            rs = r * SCALE
            pair = []
            for k in (_disk(rs * 0.92), _disk(rs * 0.95, 0.72)):
                R = (k.shape[0] - 1) // 2
                pair.append((np.fft.rfft2(k, self.shape), R))
            self.kernels.append(pair)
        # 每個「(目前/下一顆位置, 階)」的圓盤遮罩
        self._slot_masks: Dict[Tuple[int, int, int], Tuple[np.ndarray, np.ndarray, Tuple[int, int, int, int]]] = {}

    def _prep(self, img: np.ndarray) -> np.ndarray:
        x0, y0, x1, y1 = BOARD
        crop = Image.fromarray(np.ascontiguousarray(img[y0:y1, x0:x1]))
        return np.asarray(crop.resize((self.W, self.H), Image.BILINEAR)).astype(np.float64)

    def detect(self, img: np.ndarray, skip_current: bool = True) -> List[Ball]:
        a = self._prep(img)
        F = [np.fft.rfft2(a[..., c], self.shape) for c in range(3)]
        cands = []
        for t, pair in enumerate(self.kernels):
            feats = []
            for kf, R in pair:
                for c in range(3):
                    full = np.fft.irfft2(F[c] * kf, self.shape)
                    feats.append(full[R:R + self.H, R:R + self.W])
            d = np.linalg.norm(np.stack(feats, -1) - COLORS[t], axis=-1)
            # 7×7 鄰域內的最小值＝候選中心
            p = 3
            win = _min_filter(d, p)
            ys, xs = np.nonzero((d < BALL_MAX_DIST) & (d <= win))
            for y, x in zip(ys, xs):
                cands.append((float(d[y, x]), t, float(x), float(y)))
        cands.sort()
        chosen: List[Tuple[float, int, float, float]] = []
        for s, t, x, y in cands:
            r = RADIUS[t] * SCALE
            if all(np.hypot(x - x2, y - y2) >= 0.8 * (r + RADIUS[t2] * SCALE) for _, t2, x2, y2 in chosen):
                chosen.append((s, t, x, y))
        bx0, by0 = BOARD[0], BOARD[1]
        out = []
        for s, t, x, y in chosen:
            X, Y = bx0 + x / SCALE, by0 + y / SCALE
            if skip_current and Y < WARN_LINE - 3 and abs(X - CUR_SLOT[0]) < 60:
                continue                                    # 頂端那顆是「目前的球」，不是棋盤上的
            out.append(Ball(t, X, Y, RADIUS[t], round(s, 1)))
        return out

    def classify_slot(self, img: np.ndarray, slot: Tuple[int, int],
                      clip: Optional[Tuple[int, int]] = None) -> Tuple[int, float]:
        """某個固定位置（目前／下一顆）是哪一階。回傳 (階, 距離)；距離 > SLOT_MAX_DIST＝那裡沒有球。"""
        cx, cy = slot
        best = (-1, 1e9)
        for t in range(len(RADIUS)):
            key = (cx, cy, t)
            if key not in self._slot_masks:
                r = RADIUS[t]
                R = int(np.ceil(r))
                y0, y1, x0, x1 = cy - R, cy + R + 1, cx - R, cx + R + 1
                yy, xx = np.mgrid[y0:y1, x0:x1]
                d = np.hypot(xx - cx, yy - cy)
                ok = np.ones_like(d, dtype=bool) if clip is None else (yy >= clip[0]) & (yy <= clip[1])
                self._slot_masks[key] = ((d < r * 0.92) & ok, (d < r * 0.95) & (d > r * 0.72) & ok, (y0, y1, x0, x1))
            m1, m2, (y0, y1, x0, x1) = self._slot_masks[key]
            patch = img[max(y0, 0):y1, max(x0, 0):x1].astype(np.float64)
            if patch.shape[:2] != m1.shape:
                continue
            f = np.concatenate([patch[m1].mean(0), patch[m2].mean(0)])
            e = float(np.linalg.norm(f - COLORS[t]))
            if e < best[1]:
                best = (t, e)
        return best

    def current(self, img: np.ndarray) -> Tuple[int, float]:
        t, e = self.classify_slot(img, CUR_SLOT, CUR_CLIP)
        if t >= DROPPABLE:
            return -1, 1e9
        return t, e

    def next_ball(self, img: np.ndarray) -> Tuple[int, float]:
        t, e = self.classify_slot(img, NEXT_SLOT)
        if t >= DROPPABLE:
            return -1, 1e9
        return t, e
