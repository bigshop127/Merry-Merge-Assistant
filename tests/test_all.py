"""離線測試：不連模擬器、不點任何東西。用 tests/frames 裡的真實截圖（排行榜等其他區域已塗黑）。

執行：python -m unittest discover -s tests -v
"""
from __future__ import annotations

import os
import sys
import tempfile
import unittest

import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

import bluestacks  # noqa: E402
import bot as botmod  # noqa: E402
import strategy  # noqa: E402
import vision  # noqa: E402
from adb_io import AdbError  # noqa: E402


class _NoSubprocess:
    """保險：測試中 bluestacks 模組絕對不能真的執行 taskkill／開模擬器。"""
    TimeoutExpired = Exception

    def run(self, *a, **k):
        raise AssertionError(f"test tried to run {a}")

    Popen = run


bluestacks.subprocess = _NoSubprocess()


def frame(name: str) -> np.ndarray:
    return np.asarray(Image.open(os.path.join(HERE, "frames", name + ".png")).convert("RGB"))


class VisionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.det = vision.BallDetector()

    def test_screen_states(self):
        want = {"menu": "menu", "play_start": "playing", "play_mid": "playing", "play_full": "playing",
                "play_end": "playing", "cooldown": "playing", "play_late": "playing",
                "result_timeout": "result", "result_line": "result", "confirm": "confirm",
                "no_energy": "no_energy", "endless_play": "playing"}
        for name, st in want.items():
            self.assertEqual(vision.screen_state(frame(name)), st, name)
        self.assertEqual(vision.screen_state(frame("line_dialog")), "line_dialog")   # 12/20 無限模式警戒線提示框
        self.assertEqual(vision.screen_state(np.zeros((720, 1280, 3), np.uint8)), "unknown")

    def test_english_game_screens(self):
        # 12/15 BlueStacks「2」英文版遊戲（活動叫 Merry Merge）
        self.assertEqual(vision.screen_state(frame("menu_en_locked")), "menu")
        self.assertEqual(vision.screen_state(frame("play_en")), "playing")
        self.assertEqual(vision.screen_state(frame("result_en")), "result")
        self.assertEqual(vision.end_reason(frame("result_en")), "timeout")
        self.assertEqual(vision.screen_state(frame("result_line_en")), "result")
        self.assertEqual(vision.end_reason(frame("result_line_en")), "line")
        self.assertEqual(vision.screen_state(frame("confirm_en")), "confirm")        # Start a new round?
        self.assertEqual(vision.screen_state(frame("no_energy_en")), "no_energy")    # Insufficient Energy!
        self.assertEqual(vision.screen_state(frame("leave_en")), "unknown")          # Progress saved. Leave?（不能當成確定框）
        self.assertEqual(vision.screen_state(frame("menu_en")), "menu")
        self.assertFalse(vision.endless_locked(frame("menu_en")))                     # 解鎖後變黃

    def test_endless_locked(self):
        self.assertTrue(vision.endless_locked(frame("menu_en_locked")))     # 灰色按鈕＝還沒解鎖
        self.assertFalse(vision.endless_locked(frame("menu")))             # 黃色＝已解鎖

    def test_end_reason(self):
        self.assertEqual(vision.end_reason(frame("result_timeout")), "timeout")
        self.assertEqual(vision.end_reason(frame("result_line")), "line")

    def test_current_and_next(self):
        self.assertEqual(self.det.current(frame("play_start"))[0], 1)       # 襪子
        self.assertEqual(self.det.next_ball(frame("play_start"))[0], 0)     # 帽子
        self.assertEqual(self.det.current(frame("play_full"))[0], 0)
        self.assertEqual(self.det.next_ball(frame("play_full"))[0], 2)
        self.assertEqual(self.det.current(frame("play_late"))[0], 3)        # 拐杖糖
        # 出球冷卻中：頂端沒有球
        self.assertGreater(self.det.current(frame("cooldown"))[1], vision.SLOT_MAX_DIST)

    def test_board_mid(self):
        # 2026-12-14 人工核對過的盤面：23 顆，每一顆都對
        tiers = sorted(b.tier for b in self.det.detect(frame("play_mid")))
        self.assertEqual(tiers, [0] * 4 + [1] * 4 + [2] * 7 + [3] * 3 + [4] * 4 + [5])

    def test_board_late_high_tiers(self):
        tiers = sorted(b.tier for b in self.det.detect(frame("play_late")))
        for t in (6, 7, 8):                                                 # 花圈、雪花餅乾、薑餅人
            self.assertIn(t, tiers)

    def test_min_filter_matches_window_min(self):
        # 12/16 加速：分兩次取最小值，要跟一次取整個 7×7 方塊的結果一模一樣（含邊緣）
        rng = np.random.default_rng(1)
        for shape in ((328, 303), (5, 9), (1, 1)):
            d = rng.random(shape)
            padded = np.pad(d, 3, mode="edge")
            ref = np.lib.stride_tricks.sliding_window_view(padded, (7, 7)).min(axis=(-1, -2))
            self.assertTrue(np.array_equal(vision._min_filter(d, 3), ref), shape)

    def test_fft_size_is_smooth(self):
        self.assertEqual(vision._fft_size(421), 432)
        self.assertEqual(vision._fft_size(396), 400)
        for n in self.det.shape:
            m = n
            for f in (2, 3, 5):
                while m % f == 0:
                    m //= f
            self.assertEqual(m, 1, n)

    def test_detect_is_fast_enough(self):
        import time
        img = frame("play_full")
        self.det.detect(img)
        t = time.perf_counter()
        self.det.detect(img)
        self.assertLess(time.perf_counter() - t, 1.0)


class ShiftToleranceTest(unittest.TestCase):
    """圈選畫面模式：手拉的框歪幾個像素也要認得畫面（12/20 PC 版 Infinity Kingdom「認不出畫面」）。"""

    def tearDown(self):
        vision.shift_tolerance = 0

    def test_shifted_frames_need_tolerance(self):
        cases = {"play_en": "playing", "menu_en": "menu", "confirm_en": "confirm",
                 "no_energy_en": "no_energy", "result_en": "result", "menu": "menu"}
        for name, want in cases.items():
            img = frame(name)
            for dx, dy in ((3, 0), (-4, 2), (5, -5), (-6, 1)):
                sh = np.roll(np.roll(img, dx, axis=1), dy, axis=0)
                vision.shift_tolerance = 0
                if (dx, dy) == (5, -5):
                    self.assertEqual(vision.screen_state(sh), "unknown", name)     # 沒容許位移就認不出（原本的問題）
                vision.shift_tolerance = vision.SHIFT_SEARCH_PX
                self.assertEqual(vision.screen_state(sh), want, (name, dx, dy))

    def test_tolerance_does_not_confuse_screens(self):
        vision.shift_tolerance = vision.SHIFT_SEARCH_PX
        for name in ("leave_en", "leave_zh", "leave_challenge_zh"):
            self.assertEqual(vision.screen_state(frame(name)), "unknown", name)
        self.assertEqual(vision.end_reason(frame("result_timeout")), "timeout")
        self.assertEqual(vision.end_reason(frame("result_line_en")), "line")


class StrategyTest(unittest.TestCase):
    def B(self, t, x, y):
        return vision.Ball(t, x, y, vision.RADIUS[t], 0.0)

    def test_drops_onto_same_tier(self):
        balls = [self.B(2, 450, vision.FLOOR - 50), self.B(0, 800, vision.FLOOR - 37)]
        x, _ = strategy.choose(2, None, balls)
        y, hit = strategy.land(x, vision.RADIUS[2], strategy._bodies(balls))
        self.assertIn(2, [h[0] for h in hit])                       # 落點會碰到那顆鈴鐺

    def test_is_late(self):
        self.assertFalse(strategy.is_late([]))
        self.assertFalse(strategy.is_late([self.B(3, 600, vision.FLOOR - 57)]))
        self.assertFalse(strategy.is_late([self.B(0, 600, vision.WARN_LINE + 100)]))  # 懸空（還在掉）不算
        tower = [self.B(5, 600, vision.FLOOR - 70), self.B(5, 600, vision.FLOOR - 210), self.B(5, 600, vision.FLOOR - 350)]
        self.assertTrue(strategy.is_late(tower))                                       # 疊起來：球頂 y≈262
        self.assertTrue(strategy.is_late(vision.BallDetector().detect(frame("play_mid"))))   # 實機盤面：球頂 y≈144

    def test_falling_ball_does_not_make_it_late(self):
        # v1.5.1：12/16 實機截圖，襪子還在半空中掉（500,198）。全部的球算最高點會被誤判成後期
        balls = vision.BallDetector().detect(frame("play_falling"))
        self.assertLess(strategy.highest_point(balls), vision.WARN_LINE + strategy.LATE_MARGIN)
        rest = strategy.resting(balls)
        self.assertEqual(len(rest), len(balls) - 1)
        self.assertFalse(any(abs(b.x - 500) < 10 and abs(b.y - 198) < 10 for b in rest))
        self.assertFalse(strategy.is_late(balls))
        for n in ("play_mid", "play_full", "play_end"):                  # 停穩的盤面：每顆都算撐著
            bs = vision.BallDetector().detect(frame(n))
            self.assertEqual(len(strategy.resting(bs)), len(bs), n)

    def test_same_board(self):
        a = [self.B(0, 400, 600), self.B(3, 700, 500)]
        self.assertTrue(strategy.same_board(a, list(reversed(a))))
        self.assertTrue(strategy.same_board(a, [self.B(0, 403, 597), self.B(3, 700, 504)]))   # 認球的小抖動
        self.assertFalse(strategy.same_board(a, [self.B(0, 400, 620), self.B(3, 700, 500)]))  # 還在滾／掉
        self.assertFalse(strategy.same_board(a, a[:1]))                                       # 剛合成、少一顆
        self.assertFalse(strategy.same_board(a, [self.B(1, 400, 600), self.B(3, 700, 500)]))

    def test_late_mode_keeps_away_from_line(self):
        # 左邊疊得很高（球頂離警戒線約 60px），右邊還是空的：後期不能再往高處放
        tower = [self.B(5, 420, vision.FLOOR - 70), self.B(5, 420, vision.FLOOR - 210),
                 self.B(5, 420, vision.FLOOR - 350), self.B(4, 440, vision.FLOOR - 480)]
        for t in range(vision.DROPPABLE):
            xl, _ = strategy.choose(t, None, tower, late=True)
            xe, _ = strategy.choose(t, None, tower, late=False)
            yl, _ = strategy.land(xl, vision.RADIUS[t], strategy._bodies(tower))
            ye, _ = strategy.land(xe, vision.RADIUS[t], strategy._bodies(tower))
            self.assertGreaterEqual(yl - vision.RADIUS[t], vision.WARN_LINE + strategy.LATE_DANGER_MARGIN, t)
            self.assertGreaterEqual(yl, ye - 1, t)                     # 後期落點不會比平常高

    def test_stays_inside_board(self):
        for t in range(vision.DROPPABLE):
            x, _ = strategy.choose(t, 0, [])
            self.assertGreaterEqual(x, vision.BOARD[0] + vision.RADIUS[t])
            self.assertLessEqual(x, vision.BOARD[2] - vision.RADIUS[t])

    def test_avoids_warning_line(self):
        # 左半邊堆到快頂，右半邊空的：不要再往左邊放
        tall = [self.B(4, 400, y) for y in range(620, 180, -126)]
        x, _ = strategy.choose(1, None, tall)
        self.assertGreater(x, 520)

    def test_land_on_floor(self):
        y, hit = strategy.land(600, 37, [])
        self.assertEqual(y, vision.FLOOR - 37)
        self.assertEqual(hit, [])


class FakeClock:
    def __init__(self):
        self.t = 0.0

    def now(self):
        return self.t

    def sleep(self, s):
        self.t += s


class FakeDevice:
    """假模擬器：照遊戲規則換畫面。放球後頂端空 1.25 秒才出下一顆；放滿 drops_per_game 顆就結算。"""

    def __init__(self, clock, start="menu", drops_per_game=4, ignore_first_drop=False, adb_failures=0, energy=None,
                 locked_games=0, outage_after_ignore=0, play_frame="play_start", fading_result=0,
                 marks=False, start_challenge=False, back_works=True):
        self.clock = clock
        self.state = start
        self.drops = 0
        self.drops_per_game = drops_per_game
        self.empty_until = -1.0
        self.ignore_first_drop = ignore_first_drop
        self.adb_failures = adb_failures
        self.outage_after_ignore = outage_after_ignore   # 第一顆被忽略後，接著 adb 斷幾次（12/16 實機：截圖逾時 8 秒）
        self.energy = energy                             # 無限模式：每放一顆扣 1（None＝不限）
        self.taps = []
        self.energy_popup = False                        # True＝能量用完時像實機一樣跳「能量不足！」框
        self.locked_games = locked_games                 # 無限模式還沒解鎖：要打這麼多局挑戰模式才會解鎖
        self.challenge = False                           # 目前這一局是挑戰模式
        self.challenge_games = 0
        self.F = {n: frame(n) for n in ("menu", "menu_en_locked", "play_start", "cooldown", "result_timeout",
                                        "confirm", "no_energy")}
        self.F["play_start"] = frame(play_frame)
        self.fading_result = fading_result               # 結算框淡入中（字還沒出來）的截圖要給幾次
        self.F["result_fading"] = frame("result_fading")          # 遊戲中（頂端有球）的畫面；play_mid＝後期盤面
        self.F["leave"] = frame("leave_en")
        self.F["leave_challenge"] = frame("leave_challenge_zh")
        # marks＝棋盤右上角照實機畫（無限模式有黃色「存檔」鈕、挑戰模式沒有）；不開就跟舊測資一樣是黑的（看不出模式）
        self.marks = marks
        self.challenge = start_challenge
        self.back_works = back_works                     # False＝按返回沒反應
        if marks:
            for mode, src in (("endless", frame("board_endless_en")), ("challenge", frame("board_challenge"))):
                for n in ("play_start", "cooldown"):
                    img = self.F[n].copy()
                    x0, y0, x1, y1 = vision.SAVE_BTN
                    img[y0:y1, x0:x1] = src[y0:y1, x0:x1]
                    self.F[f"{n}_{mode}"] = img

    def screenshot(self):
        self.clock.t += 0.15
        if self.adb_failures > 0:
            self.adb_failures -= 1
            raise AdbError("device offline")
        if self.state == "menu":
            return self.F["menu_en_locked"] if self.locked_games > 0 else self.F["menu"]
        if self.state == "playing":
            n = "cooldown" if self.clock.t < self.empty_until else "play_start"
            if self.marks:
                n += "_challenge" if self.challenge else "_endless"
            return self.F[n]
        if self.state == "leave":
            # 實機：無限模式棋盤跳「Progress saved. Leave?」、挑戰模式棋盤跳「中途退出進度不會保存…」（版面一樣）
            return self.F["leave_challenge"] if self.challenge else self.F["leave"]
        if self.state == "result":
            if self.fading_result > 0:
                self.fading_result -= 1
                return self.F["result_fading"]
            return self.F["result_timeout"]
        if self.state == "confirm":
            return self.F["confirm"]
        if self.state == "no_energy":
            return self.F["no_energy"]
        return np.zeros((720, 1280, 3), np.uint8)

    def tap(self, x, y):
        self.taps.append((int(x), int(y)))
        if self.state == "menu" and (x, y) == botmod.TAP_ENDLESS:
            if self.locked_games > 0:
                return                                   # 灰色按鈕點了沒用（只跳提示字）
            self.state, self.drops, self.challenge = "playing", 0, False
        elif self.state == "menu" and (x, y) == botmod.TAP_CHALLENGE:
            self.state, self.drops, self.challenge = "playing", 0, True
        elif self.state == "result" and (x, y) == botmod.TAP_EXIT:
            if self.challenge:
                self.challenge_games += 1
                self.locked_games = max(0, self.locked_games - 1)
            self.state = "menu"
        elif self.state == "playing" and (x, y) == botmod.TAP_BACK:
            if self.back_works:
                self.state = "leave"                     # 「Progress saved. Leave?」
        elif self.state == "leave" and (x, y) == botmod.TAP_LEAVE:
            self.state = "menu"
        elif self.state == "playing" and y == botmod.DROP_Y:
            if self.ignore_first_drop:
                self.ignore_first_drop = False
                self.adb_failures += self.outage_after_ignore
                return
            if self.clock.t < self.empty_until + 0.15:
                return                                   # 冷卻中、或新球剛出現 0.15 秒內點了沒用（實機觀察到的）
            if self.energy is not None:
                if self.energy <= 0:
                    if self.energy_popup:
                        self.state = "no_energy"
                    return                               # 能量用完：點了沒反應
                self.energy -= 1
            self.drops += 1
            self.empty_until = self.clock.t + 1.25
            if self.drops >= self.drops_per_game:
                self.state = "result"
        elif self.state == "result" and (x, y) == botmod.TAP_RESTART:
            self.state = "confirm"
        elif self.state == "no_energy" and (x, y) == botmod.TAP_NO_ENERGY_OK:
            self.state = "playing_closed"
        elif self.state == "confirm" and (x, y) == botmod.TAP_CONFIRM:
            self.state, self.drops = "playing", 0
        else:
            raise AssertionError(f"unexpected tap {x},{y} on {self.state}")

    def forget(self):
        pass


def make_bot(dev, clock, games=1, mode="endless"):
    logs = []
    b = botmod.Bot(dev, games=games, mode=mode, log=logs.append, sleep=clock.sleep, now=clock.now)
    return b, logs


class BotTest(unittest.TestCase):
    def test_one_game_from_menu_stops_on_result(self):
        c = FakeClock()
        dev = FakeDevice(c)
        b, _ = make_bot(dev, c)
        self.assertEqual(b.run(), "done")
        self.assertEqual(dev.state, "result")                       # 停在結算，沒按再來一次
        self.assertEqual(dev.taps[0], botmod.TAP_ENDLESS)                  # 正式入口＝右邊「無限模式」
        self.assertEqual(sum(1 for t in dev.taps if t[1] == botmod.DROP_Y), 4)
        self.assertNotIn(botmod.TAP_RESTART, dev.taps)
        self.assertEqual(b.records[0].end, "timeout")
        self.assertEqual(b.records[0].moves, 4)

    def test_never_taps_while_ball_not_ready(self):
        c = FakeClock()
        dev = FakeDevice(c, drops_per_game=6)
        b, _ = make_bot(dev, c)
        b.run()
        drops = [t for t in b.taps if t[0] == "drop"]
        self.assertEqual(len(drops), 6)                              # 冷卻中、新球剛出現時都沒有白點

    def test_two_games_restart(self):
        c = FakeClock()
        dev = FakeDevice(c)
        b, _ = make_bot(dev, c, games=2)
        self.assertEqual(b.run(), "done")
        self.assertEqual(len(b.records), 2)
        self.assertEqual(dev.taps.count(botmod.TAP_RESTART), 1)
        self.assertEqual(dev.taps.count(botmod.TAP_CONFIRM), 1)

    def test_start_on_result_screen_plays_one_new_game(self):
        c = FakeClock()
        dev = FakeDevice(c, start="result")
        b, _ = make_bot(dev, c)
        self.assertEqual(b.run(), "done")
        self.assertEqual(len(b.records), 1)
        self.assertEqual(dev.state, "result")

    def test_unknown_screen_stops_without_tapping(self):
        c = FakeClock()
        dev = FakeDevice(c, start="blank")
        b, _ = make_bot(dev, c)
        self.assertEqual(b.run(), "unknown")
        self.assertEqual(dev.taps, [])

    def test_ignored_tap_is_retried(self):
        c = FakeClock()
        dev = FakeDevice(c, start="playing", drops_per_game=2, ignore_first_drop=True)
        b, logs = make_bot(dev, c)
        self.assertEqual(b.run(), "done")
        self.assertEqual(dev.drops, 2)
        self.assertTrue(any("沒點到" in m for m in logs))

    def test_out_of_energy_stops(self):
        c = FakeClock()
        dev = FakeDevice(c, drops_per_game=50, energy=5)
        b, _ = make_bot(dev, c)
        self.assertEqual(b.run(), "no_energy")
        self.assertEqual(dev.drops, 5)
        self.assertLessEqual(len([t for t in b.taps if t[0] == "drop"]), 5 + 12)

    def test_energy_popup_is_closed_and_stops(self):
        c = FakeClock()
        dev = FakeDevice(c, drops_per_game=50, energy=4)
        dev.energy_popup = True
        b, logs = make_bot(dev, c)
        self.assertEqual(b.run(), "no_energy")
        self.assertEqual(dev.drops, 4)
        self.assertEqual(dev.taps[-1], botmod.TAP_NO_ENERGY_OK)           # 按「確定」關掉提示框
        self.assertEqual(b.records[0].end, "energy")
        self.assertTrue(any("能量用完" in m for m in logs))

    def test_long_endless_game_is_not_cut(self):
        c = FakeClock()
        dev = FakeDevice(c, drops_per_game=400)                    # 無限模式沒計時，400 手（約 12 分鐘）也照玩
        b, _ = make_bot(dev, c)
        b.det.detect = lambda img, **k: []                          # 這項只測流程，不用真的認球（省時間）
        self.assertEqual(b.run(), "done")
        self.assertEqual(b.records[0].moves, 400)
        self.assertGreater(c.t, 10 * 60)

    def test_input_locked_briefly_does_not_stop(self):
        # 實機：合成動畫時遊戲鎖輸入約 1 秒，常常連續 2–3 次沒點到，不能當成能量用完
        c = FakeClock()
        dev = FakeDevice(c, drops_per_game=6)
        orig_tap = dev.tap
        state = {"locked_until": -1.0, "n": 0}

        def tap(x, y):
            if y == botmod.DROP_Y and dev.state == "playing":
                state["n"] += 1
                if state["n"] == 3:
                    state["locked_until"] = c.t + 2.5
                if c.t < state["locked_until"]:
                    dev.taps.append((int(x), int(y)))
                    return
            orig_tap(x, y)
        dev.tap = tap
        b, _ = make_bot(dev, c)
        self.assertEqual(b.run(), "done")
        self.assertEqual(dev.drops, 6)

    def test_adb_errors_are_retried(self):
        c = FakeClock()
        dev = FakeDevice(c, adb_failures=2)
        b, _ = make_bot(dev, c)
        self.assertEqual(b.run(), "done")

    def test_adb_gives_up(self):
        c = FakeClock()
        dev = FakeDevice(c, adb_failures=99)
        b, _ = make_bot(dev, c)
        self.assertEqual(b.run(), "adb")

    def test_stop_event(self):
        c = FakeClock()
        dev = FakeDevice(c, drops_per_game=50)
        b, _ = make_bot(dev, c)
        orig = c.sleep

        def sleep(s):
            orig(s)
            if c.t > 5:
                b.stop.set()
        b._sleep = sleep
        self.assertEqual(b.run(), "stopped")

    def test_locked_endless_plays_challenge_then_endless(self):
        c = FakeClock()
        dev = FakeDevice(c, locked_games=1)
        b, logs = make_bot(dev, c)
        self.assertEqual(b.run(), "done")
        self.assertEqual(dev.taps[0], botmod.TAP_CHALLENGE)           # 沒解鎖才點挑戰模式
        self.assertEqual(dev.challenge_games, 1)
        self.assertIn(botmod.TAP_EXIT, dev.taps)                      # 挑戰模式結算 → 退出回主畫面
        self.assertIn(botmod.TAP_ENDLESS, dev.taps)                   # 解鎖後改玩無限模式
        self.assertFalse(dev.challenge)                               # 最後停在無限模式那一局的結算
        self.assertEqual(dev.state, "result")
        self.assertEqual(len(b.records), 1)                           # 挑戰模式那局不算局數
        self.assertTrue(any("3000" in m for m in logs))
        self.assertTrue(any("已經解鎖" in m for m in logs))
        self.assertFalse(b.unlocking)

    def test_still_locked_gives_up(self):
        c = FakeClock()
        dev = FakeDevice(c, locked_games=99)
        b, _ = make_bot(dev, c)
        b.det.detect = lambda img, **k: []
        self.assertEqual(b.run(), "locked")
        self.assertEqual(dev.challenge_games, botmod.UNLOCK_MAX_GAMES)
        self.assertNotIn(botmod.TAP_ENDLESS, dev.taps)

    def test_tap_whitelist(self):
        c = FakeClock()
        b, _ = make_bot(FakeDevice(c), c)
        with self.assertRaises(ValueError):
            b.tap(283, 596, "challenge")                             # 左邊「挑戰模式」不點
        with self.assertRaises(ValueError):
            b.tap(1000, botmod.DROP_Y, "outside board")


class ModeSwitchTest(unittest.TestCase):
    """12/17 雷電實機發現：開始時遊戲停在另一個模式的畫面，面板選的模式沒生效。"""

    def test_board_mode_real_frames(self):
        self.assertEqual(vision.board_mode(frame("board_endless_en")), "endless")     # 右上黃色 Save
        self.assertEqual(vision.board_mode(frame("board_challenge")), "challenge")    # 中文挑戰模式棋盤
        self.assertIsNone(vision.board_mode(frame("play_start")))                    # 那塊遮黑＝看不出來
        self.assertEqual(vision.screen_state(frame("board_endless_en")), "playing")
        self.assertEqual(vision.screen_state(frame("board_challenge")), "playing")

    def test_two_button_dialog(self):
        # leave_en＝英文版無限模式；leave_zh＝中文版無限模式「進度已保存，是否離開？」；
        # leave_challenge_zh＝中文版挑戰模式「中途退出進度不會保存…」→「不玩了」（12/17 晚雷電實機，版面同一個）
        for n in ("leave_en", "leave_zh", "leave_challenge_zh"):
            self.assertTrue(vision.two_button_dialog(frame(n)), n)
            self.assertEqual(vision.screen_state(frame(n)), "unknown", n)        # 不能當成「確定」框或能量不足框
        for n in ("no_energy", "no_energy_en", "play_en", "board_endless_en", "result_en", "menu_en"):
            self.assertFalse(vision.two_button_dialog(frame(n)), n)

    def test_endless_on_challenge_result_exits_first(self):
        c = FakeClock()
        dev = FakeDevice(c, start="result", start_challenge=True)
        b, logs = make_bot(dev, c)
        self.assertEqual(b.run(), "done")
        self.assertEqual(dev.taps[0], botmod.TAP_EXIT)                  # 不按「再來一次」
        self.assertNotIn(botmod.TAP_RESTART, dev.taps)
        self.assertIn(botmod.TAP_ENDLESS, dev.taps)
        self.assertFalse(dev.challenge)                                # 玩的是無限模式
        self.assertEqual(len(b.records), 1)
        self.assertTrue(any("退出遊戲" in m for m in logs))
        self.assertFalse(b.switching)

    def test_challenge_on_result_still_tries_again(self):
        c = FakeClock()
        dev = FakeDevice(c, start="result", start_challenge=True)
        b, _ = make_bot(dev, c, mode="challenge")
        self.assertEqual(b.run(), "done")
        self.assertEqual(dev.taps[0], botmod.TAP_RESTART)
        self.assertNotIn(botmod.TAP_EXIT, dev.taps)

    def test_endless_on_challenge_board_leaves_first(self):
        c = FakeClock()
        dev = FakeDevice(c, start="playing", start_challenge=True, marks=True)
        b, logs = make_bot(dev, c)
        self.assertEqual(b.run(), "done")
        self.assertEqual(dev.taps[:3], [botmod.TAP_BACK, botmod.TAP_LEAVE, botmod.TAP_ENDLESS])
        self.assertFalse(dev.challenge)
        self.assertEqual(len(b.records), 1)
        self.assertEqual(sum(1 for t in dev.taps if t[1] == botmod.DROP_Y), 4)   # 挑戰模式棋盤上一顆都沒放
        self.assertTrue(any("不玩了" in m for m in logs))                    # 挑戰模式的框是「不玩了」

    def test_challenge_on_endless_board_leaves_first(self):
        c = FakeClock()
        dev = FakeDevice(c, start="playing", start_challenge=False, marks=True)
        b, logs = make_bot(dev, c, mode="challenge")
        self.assertEqual(b.run(), "done")
        self.assertEqual(dev.taps[:3], [botmod.TAP_BACK, botmod.TAP_LEAVE, botmod.TAP_CHALLENGE])
        self.assertTrue(dev.challenge)
        self.assertTrue(any("離開遊戲" in m for m in logs))

    def test_ldplayer_chinese_screens(self):
        # 12/17 晚雷電中文版：中文字縮完比 BlueStacks 窄，舊樣板「計時結束」差 30.8（門檻 25）→ 結束原因變「?」，
        # 「挑戰成功」24.6、「趣味合合樂」23.5 也在門檻邊緣；加了 templates\ld\
        img = frame("result_timeout_ld")
        self.assertEqual(vision.screen_state(img), "result")
        self.assertEqual(vision.end_reason(img), "timeout")
        self.assertEqual(vision.screen_state(frame("menu_ld")), "menu")
        self.assertEqual(vision.screen_state(frame("no_energy_ld")), "no_energy")   # BlueStacks 樣板差 5.8，夠用
        self.assertEqual(vision.screen_state(frame("confirm_ld")), "confirm")       # 是否要重開一局？差 5.2
        self.assertFalse(vision.endless_locked(frame("menu_ld")))

    def test_right_board_plays_on(self):
        for mode, chal in (("endless", False), ("challenge", True)):
            c = FakeClock()
            dev = FakeDevice(c, start="playing", start_challenge=chal, marks=True)
            b, _ = make_bot(dev, c, mode=mode)
            self.assertEqual(b.run(), "done", mode)
            self.assertNotIn(botmod.TAP_BACK, dev.taps, mode)
            self.assertEqual(len(b.records), 1, mode)

    def test_full_flow_from_menu_with_marks(self):
        for mode in ("endless", "challenge"):
            c = FakeClock()
            dev = FakeDevice(c, marks=True)
            b, _ = make_bot(dev, c, mode=mode, games=2)
            self.assertEqual(b.run(), "done", mode)
            self.assertNotIn(botmod.TAP_BACK, dev.taps, mode)
            self.assertEqual(b.status.games_done, 2, mode)

    def test_back_ignored_gives_up(self):
        c = FakeClock()
        dev = FakeDevice(c, start="playing", start_challenge=True, marks=True, back_works=False)
        b, _ = make_bot(dev, c)
        self.assertEqual(b.run(), "unknown")
        self.assertEqual(dev.taps.count(botmod.TAP_BACK), botmod.SWITCH_MAX_TRIES)
        self.assertEqual(sum(1 for t in dev.taps if t[1] == botmod.DROP_Y), 0)  # 沒在錯的模式上亂放球

    def test_switch_taps_not_allowed_otherwise(self):
        c = FakeClock()
        b, _ = make_bot(FakeDevice(c), c)
        for t in (botmod.TAP_BACK, botmod.TAP_EXIT):
            with self.assertRaises(ValueError):
                b.tap(*t, "x")


class ChallengeModeTest(unittest.TestCase):
    def test_one_challenge_game_from_menu(self):
        c = FakeClock()
        dev = FakeDevice(c)
        b, _ = make_bot(dev, c, mode="challenge")
        self.assertEqual(b.run(), "done")
        self.assertEqual(dev.taps[0], botmod.TAP_CHALLENGE)              # 選挑戰模式：點左邊
        self.assertNotIn(botmod.TAP_ENDLESS, dev.taps)
        self.assertNotIn(botmod.TAP_EXIT, dev.taps)
        self.assertTrue(dev.challenge)
        self.assertEqual(dev.state, "result")                           # 停在結算
        self.assertEqual(len(b.records), 1)

    def test_two_challenge_games_restart(self):
        c = FakeClock()
        dev = FakeDevice(c)
        b, _ = make_bot(dev, c, games=2, mode="challenge")
        self.assertEqual(b.run(), "done")
        self.assertEqual(b.status.games_done, 2)
        self.assertEqual(dev.taps.count(botmod.TAP_CHALLENGE), 1)
        self.assertEqual(dev.taps.count(botmod.TAP_RESTART), 1)
        self.assertEqual(dev.taps.count(botmod.TAP_CONFIRM), 1)

    def test_challenge_ignores_locked_endless(self):
        c = FakeClock()
        dev = FakeDevice(c, locked_games=1)                             # 無限模式沒解鎖也照樣玩挑戰模式、算局數
        b, _ = make_bot(dev, c, mode="challenge")
        self.assertEqual(b.run(), "done")
        self.assertFalse(b.unlocking)
        self.assertEqual(len(b.records), 1)
        self.assertNotIn(botmod.TAP_EXIT, dev.taps)

    def test_challenge_whitelist(self):
        c = FakeClock()
        b, _ = make_bot(FakeDevice(c), c, mode="challenge")
        with self.assertRaises(ValueError):
            b.tap(*botmod.TAP_ENDLESS, "endless")                       # 選挑戰模式就不點無限模式
        with self.assertRaises(ValueError):
            b.tap(*botmod.TAP_EXIT, "exit")

    def test_challenge_no_response_stops(self):
        c = FakeClock()
        dev = FakeDevice(c, start="playing", energy=0)                  # 點了都沒反應
        b, logs = make_bot(dev, c, mode="challenge")
        self.assertEqual(b.run(), "no_response")
        self.assertFalse(any("能量" in m for m in logs))

    def test_adb_outage_after_one_miss_is_not_no_response(self):
        # 12/16 實機第 9 局：沒點到 1 次 → 接著截圖逾時斷了約 10 秒 → 接回來後被誤判成「點了都沒反應」停手
        c = FakeClock()
        dev = FakeDevice(c, start="playing", ignore_first_drop=True, outage_after_ignore=2)
        b, logs = make_bot(dev, c, mode="challenge")
        self.assertEqual(b.run(), "done")
        self.assertEqual(b.records[0].moves, 5)                         # 被忽略那下＋4 顆
        self.assertTrue(any("沒點到" in m for m in logs))

    def test_late_board_waits_until_settled(self):
        # v1.5.0 後期放慢：盤面接近警戒線時，連續兩次認到一樣的盤面才放球
        c = FakeClock()
        dev = FakeDevice(c, start="playing", play_frame="play_mid")
        b, _ = make_bot(dev, c, mode="challenge")
        calls = []
        orig = strategy.same_board
        strategy.same_board = lambda a, bb, tol=strategy.SETTLE_TOL: calls.append(1) or orig(a, bb, tol)
        try:
            self.assertEqual(b.run(), "done")
        finally:
            strategy.same_board = orig
        self.assertEqual(b.records[0].moves, 4)
        self.assertGreaterEqual(len(calls), 3)                          # 第 2 顆起每顆都比對過盤面

    def test_result_fading_in_waits_for_end_reason(self):
        # 12/16 實機：結算框剛淡入時字還沒出來，結束原因被記成「?」
        self.assertEqual(vision.screen_state(frame("result_fading")), "result")
        self.assertEqual(vision.end_reason(frame("result_fading")), "?")
        c = FakeClock()
        dev = FakeDevice(c, start="playing", fading_result=2)
        b, logs = make_bot(dev, c, mode="challenge")
        self.assertEqual(b.run(), "done")
        self.assertEqual(b.records[0].end, "timeout")
        self.assertTrue(any("時間到" in m for m in logs))

    def test_bad_mode(self):
        c = FakeClock()
        with self.assertRaises(ValueError):
            make_bot(FakeDevice(c), c, mode="hard")


class MoveLogTest(unittest.TestCase):
    """SCASSIST_TRACE=1 時每手決策寫進 debug/moves_*.jsonl（12/17 晚加，離線分析落點用）。"""

    def test_moves_jsonl(self):
        import json
        with tempfile.TemporaryDirectory() as d:
            os.environ["SCASSIST_TRACE"] = "1"
            try:
                c = FakeClock()
                dev = FakeDevice(c)
                b = botmod.Bot(dev, games=1, mode="challenge", log=lambda m: None, sleep=c.sleep, now=c.now, debug_dir=d)
                self.assertEqual(b.run(), "done")
                b._moves_f.close()
                b._trace_f.close()
            finally:
                del os.environ["SCASSIST_TRACE"]
            name = next(n for n in os.listdir(d) if n.startswith("moves_"))
            with open(os.path.join(d, name), encoding="utf-8") as f:
                rows = [json.loads(line) for line in f]
        moves = [r for r in rows if "move" in r]
        self.assertGreater(len(moves), 0)
        self.assertEqual({"game", "move", "t", "cur", "nxt", "x", "late", "balls"}, set(moves[0]))
        self.assertEqual(rows[-1]["end"], "timeout")
        self.assertEqual(rows[-1]["moves"], len(moves))

    def test_no_log_without_env(self):
        c = FakeClock()
        b = botmod.Bot(FakeDevice(c), log=lambda m: None, sleep=c.sleep, now=c.now, debug_dir=tempfile.gettempdir())
        self.assertIsNone(b._moves_f)


class BlueStacksConfTest(unittest.TestCase):
    SAMPLE = ('bst.enable_adb_access="0"\r\nbst.enable_adb_remote_access="0"\r\n'
              'bst.instance.Pie64.adb_port="5555"\r\nbst.instance.Pie64.display_name="1"\r\n'
              'bst.instance.Pie64.status.adb_port="5555"\r\n'
              'bst.instance.Pie64_1.adb_port="5565"\r\nbst.instance.Pie64_1.display_name="2"\r\n'
              'bst.instance.Pie64_1.custom_name="中文名字"\r\n')

    def _conf(self, text):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "bluestacks.conf")
        with open(p, "wb") as f:
            f.write(text.encode("utf-8"))
        return p

    def test_instances(self):
        p = self._conf(self.SAMPLE)
        got = [(i.key, i.name, i.port) for i in bluestacks.instances(p)]
        self.assertEqual(got, [("Pie64", "1", 5555), ("Pie64_1", "2", 5565)])

    def test_enable_changes_only_that_line(self):
        p = self._conf(self.SAMPLE)
        self.assertFalse(bluestacks.adb_enabled(p))
        backup = bluestacks.write_adb_enabled(p, now=0)
        self.assertTrue(bluestacks.adb_enabled(p))
        with open(p, "rb") as f:
            new = f.read()
        with open(backup, "rb") as f:
            old = f.read()
        self.assertEqual(old, self.SAMPLE.encode("utf-8"))
        self.assertEqual(new, old.replace(b'bst.enable_adb_access="0"', b'bst.enable_adb_access="1"'))
        self.assertIn(b'bst.enable_adb_remote_access="0"', new)

    def test_enable_when_key_missing(self):
        p = self._conf('bst.instance.Pie64.adb_port="5555"\n')
        bluestacks.write_adb_enabled(p, now=0)
        self.assertTrue(bluestacks.adb_enabled(p))

    def test_missing_conf(self):
        self.assertIsNone(bluestacks.adb_enabled(os.path.join(tempfile.mkdtemp(), "nope.conf")))

    def test_enable_flow_closes_then_relaunches(self):
        p = self._conf(self.SAMPLE)
        calls = []
        orig = (bluestacks.running, bluestacks.close_bluestacks, bluestacks.launch)
        try:
            bluestacks.running = lambda *a, **k: True
            bluestacks.close_bluestacks = lambda *a, **k: calls.append("close") or True
            bluestacks.launch = lambda key: calls.append(("launch", key)) or True
            self.assertTrue(bluestacks.enable_adb("Pie64", log=lambda m: None, path=p))
        finally:
            bluestacks.running, bluestacks.close_bluestacks, bluestacks.launch = orig
        self.assertEqual(calls, ["close", ("launch", "Pie64")])
        self.assertTrue(bluestacks.adb_enabled(p))

    def test_enable_flow_aborts_if_close_fails(self):
        p = self._conf(self.SAMPLE)
        orig = (bluestacks.running, bluestacks.close_bluestacks)
        try:
            bluestacks.running = lambda *a, **k: True
            bluestacks.close_bluestacks = lambda *a, **k: False
            self.assertFalse(bluestacks.enable_adb("Pie64", log=lambda m: None, path=p))
        finally:
            bluestacks.running, bluestacks.close_bluestacks = orig
        self.assertFalse(bluestacks.adb_enabled(p))                  # 沒關掉就不改設定


if __name__ == "__main__":
    unittest.main()
