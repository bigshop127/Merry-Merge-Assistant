"""決定這一顆要放在哪個 x。

做法（2026-12-14 原型，實機 6793 分）：
  對每個候選 x，假設球垂直落下、停在第一個碰到的球上或地板上（不算滾動），打分：
    碰到同一階 → 大加分（會合成），階越高加越多
    旁邊（差一點點沒碰到）有同一階 → 小加分（滾一下可能就碰到）
    大球壓在比它小的球上面 → 扣分（小球被埋住很難再合）
    落點越高越扣分；碰到警戒線附近 → 重扣
    大球往左、小球往右（讓盤面由大到小排好）
  再把「下一個」也算進來：假設這顆放好了，下一顆最好能拿幾分，加權一半（兩步預判）。

後期（v1.5.0，12/16 使用者選「後期保守＋放慢」）：盤面最高點離警戒線不到 LATE_MARGIN 時，
  高度扣分加重、危險區加大、「大左小右」權重降低（小球優先塞低處空隙），避免疊到警戒線提早結束。
  （放慢＝等盤面停穩再認，在 bot.py。）
"""
from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

from vision import BOARD, FLOOR, RADIUS, WARN_LINE, Ball

X0, X1 = BOARD[0], BOARD[2]
STEP = 10                      # 候選 x 的間距（px）
DANGER_MARGIN = 40             # 球頂離警戒線這麼近就算危險
# 後期（12/16 實機：加速後每局放 ~175 顆，3:50～4:15 疊到警戒線的局變多）
LATE_MARGIN = 150              # 盤面最高點離警戒線不到這麼多 px＝後期（實機 1～3 分鐘時停穩的盤面最高點約 y 320–430）
LATE_HEIGHT_W = 1.2            # 後期每 px 高度扣分（平常 0.4）
LATE_DANGER_MARGIN = 80        # 後期危險區
LATE_ORDER_W = 0.3             # 後期「大左小右」權重倍數
SETTLE_TOL = 8.0               # 兩次認到的盤面，同一階的球位置差在這麼多 px 內＝停穩了

# (tier, x, y, r)
Body = Tuple[int, float, float, float]


def _bodies(balls: Sequence[Ball]) -> List[Body]:
    return [(b.tier, b.x, b.y, b.r) for b in balls]


def land(x: float, r: float, bodies: Sequence[Body]) -> Tuple[float, List[Body]]:
    """半徑 r 的球從 x 垂直落下，停的位置（中心 y）＋停下時碰到的球。"""
    y = FLOOR - r
    for b in bodies:
        dx = abs(x - b[1])
        R = r + b[3]
        if dx < R:
            yc = b[2] - math.sqrt(R * R - dx * dx)
            if yc < y:
                y = yc
    hit = [b for b in bodies if math.hypot(x - b[1], y - b[2]) < r + b[3] + 4]
    return y, hit


def evaluate(t: int, x: float, bodies: Sequence[Body], late: bool = False) -> Tuple[float, float, List[Body]]:
    """把第 t 階放在 x：回傳 (分數, 落點 y, 放完之後的盤面)。late＝後期（保守）。"""
    r = RADIUS[t]
    y, hit = land(x, r, bodies)
    score = 0.0
    merged: Optional[Body] = None
    for b in hit:
        if b[0] == t:
            score += 120 * (t + 1)
            merged = b
        elif b[0] < t and b[2] > y:
            score -= 40 * (t - b[0])
        elif b[0] == t + 1:
            score += 15
    for b in bodies:
        if b[0] == t and b not in hit and math.hypot(x - b[1], y - b[2]) < r + b[3] + 25:
            score += 30 * (t + 1)
    score -= (LATE_HEIGHT_W if late else 0.4) * (FLOOR - y)
    if y - r < WARN_LINE + (LATE_DANGER_MARGIN if late else DANGER_MARGIN):
        score -= 2000
    target_x = X0 + (X1 - X0) * (0.85 - 0.14 * t)
    score -= (LATE_ORDER_W if late else 1.0) * 0.08 * abs(x - target_x) * (1 + t * 0.3)
    after = [b for b in bodies if b is not merged]
    if merged is not None:
        nt = min(t + 1, len(RADIUS) - 1)
        after.append((nt, merged[1], max(merged[2], y), RADIUS[nt]))
    else:
        after.append((t, x, y, r))
    return score, y, after


def candidates(t: int, step: int = STEP) -> range:
    r = RADIUS[t]
    return range(int(X0 + r), int(X1 - r) + 1, step)


def choose(cur: int, nxt: Optional[int], balls: Sequence[Ball], late: Optional[bool] = None) -> Tuple[int, float]:
    """回傳 (要點的 x, 分數)。nxt 是 None＝不知道下一顆（不做兩步預判）。late 不給＝看盤面自己判斷。"""
    bodies = _bodies(balls)
    if late is None:
        late = is_late(balls)
    best: Optional[Tuple[float, int]] = None
    for x in candidates(cur):
        s, _, after = evaluate(cur, x, bodies, late)
        if nxt is not None and nxt >= 0:
            s2 = max(evaluate(nxt, x2, after, late)[0] for x2 in candidates(nxt, STEP * 2))
            s += 0.5 * s2
        if best is None or s > best[0]:
            best = (s, x)
    assert best is not None
    return best[1], best[0]


def highest_point(balls: Sequence[Ball]) -> float:
    """盤面最高點（球頂的 y，越小越高）；沒有球＝地板。"""
    return min((b.y - b.r for b in balls), default=float(FLOOR))


def resting(balls: Sequence[Ball], gap: float = 8.0, floor_gap: float = 20.0) -> List[Ball]:
    """有東西撐著的球（碰到地板，或靠在下面另一顆球上）。半空中還在掉的球不算。"""
    out = []
    for b in balls:
        if b.y + b.r >= FLOOR - floor_gap or any(
                o is not b and o.y > b.y and math.hypot(b.x - o.x, b.y - o.y) <= b.r + o.r + gap for o in balls):
            out.append(b)
    return out


def is_late(balls: Sequence[Ball]) -> bool:
    """後期＝盤面最高點離警戒線不到 LATE_MARGIN。只看撐著的球：v1.5.0 實機 77% 的「等停穩」
    是被半空中還在掉的球觸發的（每局白等約 50 秒），v1.5.1 起不算它們。"""
    return highest_point(resting(balls)) < WARN_LINE + LATE_MARGIN


def same_board(a: Sequence[Ball], b: Sequence[Ball], tol: float = SETTLE_TOL) -> bool:
    """兩次認到的盤面一樣（球數相同，每一顆在另一次都找得到同階、位置差 tol 內的球）＝盤面停穩了。"""
    if len(a) != len(b):
        return False
    left = list(b)
    for x in a:
        m = next((y for y in left if y.tier == x.tier and math.hypot(x.x - y.x, x.y - y.y) <= tol), None)
        if m is None:
            return False
        left.remove(m)
    return True
