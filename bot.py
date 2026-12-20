"""自動玩「趣味合合樂」：無限模式（預設）或挑戰模式，開始前在面板上選（12/16 起）。

只會點這幾種地方（其他一律不點）：
  活動主畫面右邊「無限模式」（選挑戰模式時改點左邊「挑戰模式」）、棋盤（放球）、結算的「再來一次」、
  「是否要重開一局？」的「確定」、「能量不足！」的「確定」（只是關掉提示框）。
選無限模式但還沒解鎖時，會先打挑戰模式到 3000 分解鎖（這時才會點結算的「退出遊戲」）。
開始時遊戲停在另一個模式的棋盤／結算框，會先按左上返回→跳出的框右邊紅鈕（無限＝「離開遊戲」、挑戰＝「不玩了」）
（或結算的「退出遊戲」）回主畫面（12/17 起；12/17 晚雷電中文版實機驗過）。
挑戰模式每局 5 分鐘、不耗能量，結算後照「玩幾局」決定要不要「再來一次」。
無限模式沒有計時，每放一顆扣 10 能量；用完會跳「能量不足！」→ 關掉提示框、停手。
萬一沒跳框但點了一直沒反應超過 5 秒，也停手（無限模式當成能量用完；挑戰模式回 no_response）。

流程：
  活動主畫面 → 點無限模式 → 遊戲中：看目前／下一顆＋棋盤 → 決定 x → 點 → 等下一顆出來 → …
  → 結算（時間到或到警戒線）→ 玩滿設定的局數就停在結算畫面；還沒滿就按「再來一次」→「確定」。
放球後遊戲要約 1.25 秒才出下一顆；等待時順便先把棋盤認好，新球一出來就馬上點。
"""
from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, List, Optional

import numpy as np
from PIL import Image

import strategy
import vision
from adb_io import AdbError
from i18n import tr

# 可以點的位置（1280×720）
TAP_ENDLESS = (767, 597)       # 活動主畫面右邊「無限模式」（正式使用的入口）
TAP_RESTART = (420, 570)       # 結算「再來一次」
TAP_CONFIRM = (778, 503)       # 「是否要重開一局？」→ 確定
TAP_NO_ENERGY_OK = (640, 503)  # 無限模式「能量不足！」→ 確定（只是關掉提示框）
# 只在「無限模式還沒解鎖」時才會點（12/15 使用者同意：沒解鎖就先打挑戰模式到 3000 分）
TAP_CHALLENGE = (283, 596)     # 活動主畫面左邊「挑戰模式」
TAP_EXIT = (880, 570)          # 挑戰模式結算「退出遊戲」→ 回活動主畫面看解鎖了沒
# 只在「開始時遊戲停在另一個模式」要退回主畫面時才會點（12/17 使用者同意）
TAP_BACK = (70, 70)            # 遊戲中左上角返回箭頭 → 跳「Progress saved. Leave?」框
TAP_LEAVE = (778, 503)         # 那個框右邊紅鈕：無限＝「離開遊戲／Leave Game」（進度保留）、挑戰＝「不玩了」（這局放棄）
DROP_Y = 300                   # 放球時點的高度（棋盤中間任何 y 都可以）

AFTER_TAP_WAIT = 0.3           # 放球後至少等這麼久才再看頂端（實測點到的話 0.15 秒內球就離開頂端）
SPAWN_SETTLE = 0.2             # 新球出現後要等這麼久才點：剛出現就點會被遊戲忽略（12/14 實測 30 手有 2 手）
PREDETECT_AFTER = 0.8          # 放球後過這麼久就先認棋盤（等出球的空檔）
PREDETECT_MAX_AGE = 0.9        # 先認好的棋盤超過這麼舊就重認
TAP_IGNORED_AFTER = 0.5        # 放球後這麼久頂端的球都沒離開＝那一下沒點到，馬上重點
NO_ENERGY_AFTER = 5.0          # 連續點了都沒反應超過這麼久＝能量用完（或被什麼擋住），停手
NO_RESPONSE_MIN_TAPS = 3       # 而且至少要連續這麼多次沒點到（12/16：只沒點到 1 次＋adb 斷線 10 秒被誤判停手）
                               # （實機：合成動畫時遊戲會鎖輸入約 1 秒，常連續 2 次沒點到，不能 3 次就停）
NO_BALL_TIMEOUT = 15.0         # 遊戲中這麼久都沒有新球＝不對勁，停手
LATE_SETTLE_MAX = 3.0          # 後期：放球後最多等這麼久讓盤面停穩（連鎖合完、球不滾了）再認棋盤決定位置
UNKNOWN_TIMEOUT = 20.0         # 認不出的畫面持續這麼久就停手
UNLOCK_MAX_GAMES = 5           # 打這麼多局挑戰模式還沒解鎖無限模式就停手（正常 1 局就夠）
SWITCH_MAX_TRIES = 2           # 退回主畫面換模式最多試幾次，不成功就停手
ADB_RETRIES = 5
MODES = ("endless", "challenge")


@dataclass
class GameRecord:
    started: float
    moves: int = 0
    max_tier: int = -1
    end: str = ""              # timeout / line / ?


@dataclass
class Status:
    state: str = "idle"
    games_done: int = 0
    games_total: int = 1
    moves: int = 0
    cur: int = -1
    nxt: int = -1
    x: Optional[int] = None
    max_tier: int = -1
    top: float = float(vision.FLOOR)
    elapsed: float = 0.0
    balls: List[vision.Ball] = field(default_factory=list)
    frame: Optional[np.ndarray] = None


class StopRequested(Exception):
    pass


class Bot:
    def __init__(self, dev, games: int = 1, mode: str = "endless", log: Callable[[str], None] = print,
                 on_status: Optional[Callable[[Status], None]] = None,
                 stop: Optional[threading.Event] = None, sleep: Callable[[float], None] = time.sleep,
                 now: Callable[[], float] = time.monotonic, results_dir: Optional[str] = None,
                 debug_dir: Optional[str] = None) -> None:
        self.dev = dev
        self.games = max(1, int(games))
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        self.mode = mode
        self.log = log
        self.on_status = on_status or (lambda s: None)
        self.stop = stop or threading.Event()
        self._sleep = sleep
        self.now = now
        self.results_dir = results_dir
        self.debug_dir = debug_dir
        self.det = vision.BallDetector()
        self.status = Status(games_total=self.games)
        self.records: List[GameRecord] = []
        self.taps: List[tuple] = []           # 測試用：點過哪些地方
        self.unlocking = False                # 正在打挑戰模式解鎖無限模式
        self.unlock_games = 0
        self.switching = False                # 開始時停在另一個模式的畫面，正在退回主畫面
        self.switch_tries = 0
        self.mode_checked = False             # 這次開始後第一個棋盤是不是選的模式，已經看過了
        self.mode_rechecks = 0
        # 每手計時記錄（找「沒點到」的原因用）：環境變數 SCASSIST_TRACE=1 才寫，寫到 debug 資料夾 trace_*.csv
        self._trace_f = None
        self._moves_f = None                  # 同時記每手決策（盤面＋落點），離線分析／重播策略用：moves_*.jsonl
        if os.environ.get("SCASSIST_TRACE") == "1" and debug_dir:
            try:
                os.makedirs(debug_dir, exist_ok=True)
                stamp = time.strftime("%Y%m%d-%H%M%S")
                self._trace_f = open(os.path.join(debug_dir, f"trace_{stamp}.csv"), "w", encoding="utf-8", buffering=1)
                self._trace_f.write("t,event,a,b,c\n")
                self._moves_f = open(os.path.join(debug_dir, f"moves_{stamp}.jsonl"), "w", encoding="utf-8", buffering=1)
            except OSError:
                self._trace_f = None
                self._moves_f = None

    # ------------------------------------------------------------ 開始時停在另一個模式
    def _mode_name(self, mode: str) -> str:
        return tr("無限模式", "Endless") if mode == "endless" else tr("挑戰模式", "Challenge")

    def _begin_switch(self, img: np.ndarray, msg: str) -> Optional[str]:
        """要退回主畫面換模式：試太多次就停手（回傳 'unknown'），否則記下來、放行返回／離開／退出鈕。"""
        if self.switch_tries >= SWITCH_MAX_TRIES:
            self._save(self.debug_dir, img, "switch_stuck")
            self.log(tr(f"試了 {self.switch_tries} 次都沒能退回主畫面換模式，先停手。",
                        f"Tried {self.switch_tries} times to go back and switch modes without success; stopping."))
            return "unknown"
        self.switch_tries += 1
        self.switching = True
        self.log(msg)
        return None

    def _check_board_mode(self, img: np.ndarray) -> Optional[str]:
        """這次開始後第一次看到棋盤：是不是面板選的模式？不是就按左上返回 → 離開，回主畫面進選的模式。
        回傳 None＝照常玩；'again'＝再看一次；'switch'＝已按返回；其他＝停手原因。看不出來（被擋住）就照常玩。"""
        board = vision.board_mode(img)
        if board is None or board == self.mode:
            self.mode_checked = True
            return None
        self.sleep(0.3)                                    # 再看一張，兩張都一樣才算數（避免轉場那一下看錯）
        img2 = self.grab()
        if vision.screen_state(img2) != "playing" or vision.board_mode(img2) != board:
            self.mode_rechecks += 1
            if self.mode_rechecks >= 5:                    # 一直對不上＝看不準，照舊接著玩
                self.mode_checked = True
            return "again"
        # 按返回跳的框兩種模式版面一樣（左藍「繼續」、右紅「離開」，12/17 雷電實機），只差字：
        # 無限＝「進度已保存，是否離開？」→「離開遊戲」；挑戰＝「中途退出進度不會保存…」→「不玩了」（這局放棄，不扣東西）
        if board == "endless":
            msg = tr("現在停在無限模式的棋盤上，但面板選的是挑戰模式：先按左上返回→「離開遊戲」回主畫面（無限模式的進度遊戲會自己存）。",
                     "The Endless board is showing but you picked Challenge: tapping Back → “Leave Game” "
                     "to return to the event screen (the game saves Endless progress).")
        else:
            msg = tr("現在停在挑戰模式的棋盤上，但面板選的是無限模式：先按左上返回→「不玩了」回主畫面（這局挑戰模式會放棄，不扣東西）。",
                     "The Challenge board is showing but you picked Endless: tapping Back → the red quit button "
                     "to return to the event screen (this Challenge round is abandoned; it costs nothing).")
        res = self._begin_switch(img2, msg)
        if res:
            return res
        self.tap(*TAP_BACK, "back")
        self.sleep(1.5)
        return "switch"

    def _trace(self, event: str, a="", b="", c="") -> None:
        if self._trace_f is not None:
            self._trace_f.write(f"{self.now():.3f},{event},{a},{b},{c}\n")

    # ------------------------------------------------------------ 小工具
    def sleep(self, s: float) -> None:
        if self.stop.is_set():
            raise StopRequested()
        self._sleep(s)
        if self.stop.is_set():
            raise StopRequested()

    def _adb(self, fn, *args):
        last: Optional[Exception] = None
        for i in range(ADB_RETRIES):
            if self.stop.is_set():
                raise StopRequested()
            try:
                return fn(*args)
            except AdbError as e:
                last = e
                self.log(tr(f"連線出問題（{e}），{2 + i * 2} 秒後重試…", f"Connection problem ({e}); retrying in {2 + i * 2}s…"))
                forget = getattr(self.dev, "forget", None)
                if forget:
                    forget()
                self.sleep(2 + i * 2)
        raise AdbError(str(last))

    def grab(self) -> np.ndarray:
        if self._trace_f is None:
            return self._adb(self.dev.screenshot)
        t = self.now()
        img = self._adb(self.dev.screenshot)
        self._trace("grab", f"{self.now() - t:.3f}")
        return img

    def tap(self, x: float, y: float, what: str) -> None:
        allowed = {TAP_RESTART, TAP_CONFIRM, TAP_NO_ENERGY_OK}
        if self.mode == "challenge":
            allowed.add(TAP_CHALLENGE)                         # 選挑戰模式：只點挑戰模式，不點無限模式
        else:
            allowed.add(TAP_ENDLESS)
        if self.unlocking:
            allowed |= {TAP_CHALLENGE, TAP_EXIT}               # 挑戰模式只在解鎖期間能點
        if self.switching:
            allowed |= {TAP_BACK, TAP_LEAVE, TAP_EXIT}         # 退回主畫面換成選的模式
        if (x, y) not in allowed and not (y == DROP_Y and vision.BOARD[0] <= x <= vision.BOARD[2]):
            raise ValueError(f"refusing to tap {x},{y}")          # 白名單以外一律不點
        self.taps.append((what, int(x), int(y)))
        self._adb(self.dev.tap, x, y)

    def _save(self, folder: Optional[str], img: np.ndarray, tag: str) -> Optional[str]:
        if not folder:
            return None
        try:
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, time.strftime("%Y%m%d-%H%M%S") + f"_{tag}.png")
            Image.fromarray(img).save(path)
            return path
        except OSError:
            return None

    def _emit(self, **kw) -> None:
        for k, v in kw.items():
            setattr(self.status, k, v)
        self.on_status(self.status)

    # ------------------------------------------------------------ 主迴圈
    def run(self) -> str:
        """玩到設定的局數為止。回傳停下來的原因：done / stopped / unknown / no_ball / no_energy / no_response / locked / adb。"""
        try:
            return self._run()
        except StopRequested:
            return "stopped"
        except AdbError as e:
            self.log(tr(f"連不到模擬器：{e}", f"Can't reach the emulator: {e}"))
            return "adb"

    def _run(self) -> str:
        game: Optional[GameRecord] = None
        want_restart = False
        unknown_since: Optional[float] = None
        menu_taps = 0
        last_state = ""
        while True:
            if self.stop.is_set():
                return "stopped"
            img = self.grab()
            st = vision.screen_state(img)
            if st != last_state:
                self._emit(state=st, frame=img)
                last_state = st
            if st != "unknown":
                unknown_since = None

            if st == "playing" and game is None and not self.mode_checked and not self.unlocking:
                res = self._check_board_mode(img)
                if res == "switch" or res == "again":
                    continue
                if res:
                    return res

            if st == "playing":
                menu_taps = 0
                want_restart = False
                if game is None:
                    game = GameRecord(started=self.now())
                    self.records.append(game)
                    if self.unlocking:
                        self.log(tr(f"挑戰模式第 {self.unlock_games + 1} 局開始（解鎖用，不算局數）。",
                                    f"Challenge game {self.unlock_games + 1} started (for the unlock; not counted)."))
                    else:
                        self.log(tr(f"第 {len(self.records)} 局開始。", f"Game {len(self.records)} started."))
                    self._emit(moves=0, max_tier=-1)
                res = self._play(game)
                if res:
                    return res
                continue

            if st == "result" and self.unlocking:
                # 解鎖用的挑戰模式局：不算進「玩幾局」，退出回主畫面看無限模式解鎖了沒
                if game is not None:
                    self.unlock_games += 1
                    self._save(self.results_dir, img, "challenge")
                    self.log(tr(f"挑戰模式第 {self.unlock_games} 局結束（放了 {game.moves} 顆），回主畫面看無限模式解鎖了沒。",
                                f"Challenge game {self.unlock_games} over ({game.moves} drops); back to the event screen to check the unlock."))
                    self.records.remove(game)
                    game = None
                self.tap(*TAP_EXIT, "exit")
                self.sleep(2.0)
                continue

            if st == "result" and game is None and not self.records and self.mode == "endless":
                # 開始時停在挑戰模式的結算框（例如剛打完挑戰模式、改選無限模式再按開始）：
                # 按「再來一次」會又打一局挑戰模式 → 改按「退出遊戲」回主畫面，再進無限模式（12/17 實機發現）
                res = self._begin_switch(img, tr("現在停在挑戰模式的結算畫面，先按「退出遊戲」回主畫面，再進無限模式。",
                                                 "The Challenge result screen is showing; tapping “Exit Game” to go back, then entering Endless."))
                if res:
                    return res
                self.tap(*TAP_EXIT, "exit")
                self.sleep(2.0)
                continue

            if st == "result":
                if game is not None:
                    game.end = vision.end_reason(img)
                    for _ in range(4):                        # 結算框還在淡入、字還沒出來：等一下再看（12/16 實機）
                        if game.end != "?":
                            break
                        self.sleep(0.5)
                        img = self.grab()
                        game.end = vision.end_reason(img)
                    self.status.games_done += 1
                    saved = self._save(self.results_dir, img, "result")
                    if self._moves_f is not None:
                        self._moves_f.write(json.dumps({"game": len(self.records), "end": game.end, "moves": game.moves,
                                                        "max_tier": int(game.max_tier), "result": saved or ""}) + "\n")
                    why = {"timeout": tr("時間到", "time up"), "line": tr("到達警戒線", "hit the warning line")}.get(game.end, "?")
                    self.log(tr(f"第 {len(self.records)} 局結束（{why}），放了 {game.moves} 顆，最高合到「{vision.tier_name(game.max_tier)}」。",
                                f"Game {len(self.records)} over ({why}): {game.moves} drops, best ball: {vision.tier_name(game.max_tier, 'en')}.")
                             + (tr(f" 結算畫面存在 {saved}", f" Result saved to {saved}") if saved else ""))
                    game = None
                    self._emit(games_done=self.status.games_done)
                if self.status.games_done >= self.games:
                    return "done"
                self.tap(*TAP_RESTART, "restart")
                want_restart = True
                self.sleep(1.5)
                continue

            if st == "no_energy":
                # 無限模式能量用完（每 4～5 分鐘才回 10 點＝一顆）：關掉提示框、這一局到此為止
                if game is not None:
                    game.end = "energy"
                    self.status.games_done += 1
                    self.log(tr(f"能量用完了：這一局放了 {game.moves} 顆，最高合到「{vision.tier_name(game.max_tier)}」。",
                                f"Out of energy: {game.moves} drops this game, best ball: {vision.tier_name(game.max_tier, 'en')}."))
                    game = None
                self._save(self.results_dir, img, "no_energy")
                self.tap(*TAP_NO_ENERGY_OK, "no_energy_ok")
                self.sleep(1.0)
                return "no_energy"

            if st == "line_dialog":
                # 無限模式疊到警戒線：「本局結束！」按確定（取消只會回到快滿的棋盤）；之後的結算由 result 處理
                self.log(tr("堆疊超過警戒線，按「確定」結束這一局。", "Stack passed the warning line; tapping OK to end this game."))
                self.tap(*TAP_CONFIRM, "line_dialog_ok")
                self.sleep(2.0)
                continue

            if st == "confirm":
                if self.status.games_done >= self.games:
                    return "done"
                self.tap(*TAP_CONFIRM, "confirm")
                want_restart = False
                self.sleep(2.0)
                continue

            if st == "menu":
                if self.switching:
                    self.switching = False
                    menu_taps = 0
                    self.log(tr("已回到活動主畫面。", "Back on the event screen."))
                if self.status.games_done >= self.games:
                    return "done"
                if self.mode == "challenge":
                    if menu_taps >= 3:
                        self._save(self.debug_dir, img, "menu_stuck")
                        self.log(tr("按了 3 次「挑戰模式」都沒進去，先停手。", "Tapped Challenge 3 times without getting in; stopping."))
                        return "unknown"
                    self.tap(*TAP_CHALLENGE, "challenge")
                    menu_taps += 1
                    self.sleep(2.5)
                    continue
                if vision.endless_locked(img):
                    if not self.unlocking:
                        self.unlocking = True
                        self.log(tr("「無限模式」還沒解鎖（按鈕是灰的）：要先在「挑戰模式」拿到 3000 分才會開放。"
                                    "現在改打挑戰模式，解鎖後自動回去玩無限模式。",
                                    "Endless mode is still locked (grey button): it opens after scoring 3000 in Challenge mode. "
                                    "Playing Challenge mode now; I'll switch to Endless once it unlocks."))
                    if self.unlock_games >= UNLOCK_MAX_GAMES:
                        self._save(self.debug_dir, img, "still_locked")
                        self.log(tr(f"打了 {self.unlock_games} 局挑戰模式，無限模式還是沒解鎖，先停手。",
                                    f"Played {self.unlock_games} Challenge games and Endless is still locked; stopping."))
                        return "locked"
                    if menu_taps >= 3:
                        self._save(self.debug_dir, img, "menu_stuck")
                        self.log(tr("按了 3 次「挑戰模式」都沒進去，先停手。", "Tapped Challenge 3 times without getting in; stopping."))
                        return "unknown"
                    self.tap(*TAP_CHALLENGE, "challenge")
                    menu_taps += 1
                    self.sleep(2.5)
                    continue
                if self.unlocking:
                    self.unlocking = False
                    menu_taps = 0
                    self.log(tr("無限模式已經解鎖了！接著玩無限模式。", "Endless mode is unlocked! Switching to Endless."))
                if menu_taps >= 3:
                    self._save(self.debug_dir, img, "menu_stuck")
                    self.log(tr("按了 3 次「無限模式」都沒進去，先停手。", "Tapped Endless 3 times without getting in; stopping."))
                    return "unknown"
                self.tap(*TAP_ENDLESS, "endless")
                menu_taps += 1
                self.sleep(2.5)
                continue

            if self.switching and vision.two_button_dialog(img):
                # 按了返回之後跳的「Progress saved. Leave?」→ 右邊紅色「離開遊戲」
                self.tap(*TAP_LEAVE, "leave")
                self.sleep(2.0)
                continue

            # 認不出的畫面：等一下（轉場、連擊橫幅、彈窗…），太久就停手
            t = self.now()
            if unknown_since is None:
                unknown_since = t
            elif t - unknown_since > UNKNOWN_TIMEOUT:
                saved = self._save(self.debug_dir, img, "unknown")
                self.log(tr(f"這個畫面認不出來，已停手。", "I don't recognise this screen, so I stopped.")
                         + (f" ({saved})" if saved else ""))
                return "unknown"
            self.sleep(0.5)

    # ------------------------------------------------------------ 一局之內
    def _play(self, game: GameRecord) -> Optional[str]:
        """玩到畫面不再是「遊戲中」為止；回傳 None＝正常離開（結算等），其他＝停手原因。"""
        last_tap = -1e9
        seen_empty = True
        appeared_at: Optional[float] = None    # 這一顆新球第一次看到的時間
        ignored = 0                             # 連續沒點到的次數
        first_ignored = 0.0                     # 這一串沒點到從什麼時候開始
        pre: Optional[List[vision.Ball]] = None
        pre_t = 0.0
        waiting_since = self.now()
        settle_ref: Optional[List[vision.Ball]] = None   # 後期：上一次認到的盤面，用來判斷停穩了沒
        while True:
            if self.stop.is_set():
                raise StopRequested()
            img = self.grab()
            if vision.screen_state(img) != "playing":
                return None
            cur, e = self.det.current(img)
            since_tap = self.now() - last_tap
            if e > vision.SLOT_MAX_DIST:
                if not seen_empty or appeared_at is not None:
                    self._trace("empty")                  # 頂端剛變空（球掉下去了）
                seen_empty = True                         # 頂端空了＝剛放的球掉下去了，等新球
                appeared_at = None
                ignored = 0
                if since_tap > PREDETECT_AFTER and pre is None:
                    pre, pre_t = self.det.detect(img), self.now()
                    self._trace("predetect", f"{pre_t:.3f}")
                if self.now() - waiting_since > NO_BALL_TIMEOUT:
                    self._save(self.debug_dir, img, "no_ball")
                    self.log(tr("遊戲中很久都沒有新球，先停手。", "No new ball for a long time; stopping."))
                    return "no_ball"
                self.sleep(0.05)
                continue
            if not seen_empty:
                if since_tap < TAP_IGNORED_AFTER:
                    self.sleep(0.05)
                    continue
                ignored += 1
                if ignored == 1:
                    first_ignored = last_tap
                if ignored >= NO_RESPONSE_MIN_TAPS and self.now() - first_ignored >= NO_ENERGY_AFTER:
                    self._save(self.debug_dir, img, "no_energy")
                    if self.mode == "challenge":
                        self.log(tr(f"連續 {ignored} 次點了都沒反應，可能被什麼擋住了，先停手。",
                                    f"{ignored} taps in a row did nothing – something may be in the way. Stopping."))
                        return "no_response"
                    self.log(tr(f"連續 {ignored} 次點了都沒反應，可能是能量用完了，先停手。",
                                f"{ignored} taps in a row did nothing – probably out of energy. Stopping."))
                    return "no_energy"
                self._trace("miss", ignored, f"{since_tap:.3f}")
                self.log(tr("剛才那一下沒點到，重點一次。", "That tap didn't land; tapping again."))
            else:
                if appeared_at is None:
                    appeared_at = self.now()
                    self._trace("appear", cur)
                if self.now() - appeared_at < SPAWN_SETTLE:
                    if pre is None:                       # 等的空檔先把棋盤認好
                        pre, pre_t = self.det.detect(img), self.now()
                    else:
                        self.sleep(0.05)
                    continue
            nxt, e2 = self.det.next_ball(img)
            if pre is not None and self.now() - pre_t <= PREDETECT_MAX_AGE:
                balls = pre
            else:
                balls = self.det.detect(img)
            late = strategy.is_late(balls)
            if late and ignored == 0 and self.now() - last_tap < LATE_SETTLE_MAX:
                # 後期放慢（12/16 使用者選定）：連續兩次認到的盤面一樣才放；
                # 也順便避開「半空中還在掉的球被當成停在那裡」
                ref = settle_ref if settle_ref is not None else (pre if pre is not balls else None)
                if ref is None or not strategy.same_board(ref, balls):
                    self._trace("settle", len(balls), f"{strategy.highest_point(balls):.0f}")
                    settle_ref, pre = balls, None
                    self.sleep(0.1)
                    continue
            x, _ = strategy.choose(cur, nxt if e2 <= vision.SLOT_MAX_DIST else None, balls, late)
            settle_ref = None
            self._trace("tap", cur, int(x), f"{strategy.highest_point(balls):.0f}{'L' if late else ''}")
            if self._moves_f is not None:
                self._moves_f.write(json.dumps({
                    "game": len(self.records), "move": game.moves + 1, "t": round(self.now() - game.started, 2),
                    "cur": int(cur), "nxt": int(nxt) if e2 <= vision.SLOT_MAX_DIST else -1, "x": int(x), "late": bool(late),
                    "balls": [[int(b.tier), round(float(b.x), 1), round(float(b.y), 1)] for b in balls]}) + "\n")
            self.tap(x, DROP_Y, "drop")
            last_tap = self.now()
            self._trace("tapped")
            waiting_since = last_tap
            seen_empty = False
            appeared_at = None
            pre = None
            game.moves += 1
            mt = max([b.tier for b in balls] + [game.max_tier, cur])
            game.max_tier = mt
            self._emit(state="playing", moves=game.moves, cur=cur, nxt=nxt if e2 <= vision.SLOT_MAX_DIST else -1,
                       x=x, max_tier=mt, top=strategy.highest_point(balls), balls=balls, frame=img,
                       elapsed=last_tap - game.started)
            self.sleep(AFTER_TAP_WAIT)
