"""趣味合合樂輔助器（Merry Merge Assistant）——「趣味合合樂」輔助器（背景操控 BlueStacks／雷電模擬器，不搶滑鼠）。

  模式     無限模式（預設，耗能量）或挑戰模式（每局 5 分鐘），開始前選
  ▶ 開始   在活動主畫面、遊戲中、結算畫面都可以按；預設玩 1 局就停
  ■ 停止   或按 F8（不用切到這個視窗）
  開啟 ADB 自動幫你把 BlueStacks／雷電的 ADB 打開（會先關掉再重開那個模擬器）
設定、記錄都放在程式旁邊：config.json、app_log.txt、results\\（每局結算截圖）、debug\\（停手時的畫面）。
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Optional

import numpy as np
from PIL import Image, ImageDraw, ImageTk

import i18n
import screen_io
import updater
from i18n import tr

APP_DIR = i18n.app_dir()
CONFIG_PATH = os.path.join(APP_DIR, "config.json")
LOG_PATH = os.path.join(APP_DIR, "app_log.txt")
DEBUG_DIR = os.path.join(APP_DIR, "debug")
RESULTS_DIR = os.path.join(APP_DIR, "results")
VERSION = "1.7.4"
APP_NAME = "趣味合合樂輔助器"          # 中文名稱
APP_NAME_EN = "Merry Merge Assistant"          # 英文名稱＝遊戲英文名（Merry Merge）＋Assistant（12/17 使用者定）


def app_name() -> str:
    return tr(APP_NAME, APP_NAME_EN)
VK_F8 = 0x77
PREVIEW_W = 303                 # 棋盤縮半
TIER_RGB = ["#2e8b57", "#5fc8d8", "#a040b0", "#e8c840", "#9be08a", "#3c78d8", "#d070b0", "#e08a3a", "#d83a2a"]


def load_config() -> dict:
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CONFIG_PATH)


def f8_pressed() -> bool:
    if os.name != "nt":
        return False
    try:
        return bool(ctypes.windll.user32.GetAsyncKeyState(VK_F8) & 0x8000)
    except Exception:
        return False


def render_preview(st) -> Image.Image:
    """棋盤縮圖＋認到的球（彩色圈）＋這一手要放的位置（紅線）。"""
    import vision
    x0, y0, x1, y1 = vision.BOARD
    s = PREVIEW_W / (x1 - x0)
    h = int((y1 - y0) * s)
    if st.frame is not None:
        im = Image.fromarray(np.ascontiguousarray(st.frame[y0:y1, x0:x1])).resize((PREVIEW_W, h), Image.BILINEAR)
    else:
        im = Image.new("RGB", (PREVIEW_W, h), (40, 10, 10))
    if st.state != "playing":
        return im
    dr = ImageDraw.Draw(im)
    for b in st.balls:
        cx, cy, r = (b.x - x0) * s, (b.y - y0) * s, b.r * s
        dr.ellipse((cx - r, cy - r, cx + r, cy + r), outline=TIER_RGB[b.tier % len(TIER_RGB)], width=2)
    wy = (vision.WARN_LINE - y0) * s
    dr.line((0, wy, PREVIEW_W, wy), fill="#ffd040", width=1)
    if st.x is not None:
        lx = (st.x - x0) * s
        dr.line((lx, 0, lx, h), fill="#ff3030", width=2)
    return im


class App:
    def __init__(self, root: tk.Tk, autostart: bool = False, games: Optional[int] = None,
                 mode: Optional[str] = None) -> None:
        self.root = root
        self.cfg = load_config()
        self.q: "queue.Queue[tuple]" = queue.Queue()
        self.worker: Optional[threading.Thread] = None
        self.stop_event = threading.Event()
        self.latest_status = None
        self.preview_img = None
        self.W = {}

        try:
            root.iconbitmap(os.path.join(getattr(sys, "_MEIPASS", APP_DIR), "icon.ico"))
        except tk.TclError:
            pass

        self.instances = []
        try:
            import emulators
            self.instances = emulators.instances()       # BlueStacks＋雷電
        except Exception:  # noqa: BLE001 — 清單只是方便選，讀不到就手動填位址
            pass
        self.v_serial = tk.StringVar(value=self.cfg.get("serial", "127.0.0.1:5555"))
        self.v_inst = tk.StringVar(value=self._inst_label_for(self.v_serial.get()))
        self.v_games = tk.StringVar(value=str(games if games else self.cfg.get("games", 1)))
        m = mode or self.cfg.get("mode", "endless")
        self.v_mode = tk.StringVar(value=m if m in ("endless", "challenge") else "endless")
        self.v_lang = tk.StringVar(value="English" if i18n.LANG == "en" else "中文")
        self.v_state = tk.StringVar()
        self.v_info = tk.StringVar()
        self.v_adb = tk.StringVar()
        self.v_source = tk.StringVar(value="screen" if self.cfg.get("source") == "screen" else "adb")
        self.v_region = tk.StringVar()

        self.build()
        self.retext()
        self.root.after(100, self.pump)
        self.root.after(60, self.watch_f8)
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.log(tr(f"{APP_NAME} v{VERSION} 已開啟。", f"{APP_NAME_EN} v{VERSION} started."))
        if autostart:
            self.root.after(800, self.start)

    # ------------------------------------------------------------ 模擬器清單
    def _inst_labels(self):
        return [i.label for i in self.instances]

    def _inst_label_for(self, serial: str) -> str:
        for i in self.instances:
            if i.serial == serial:
                return i.label
        return ""

    def _inst_for_serial(self, serial: str):
        for i in self.instances:
            if i.serial == serial:
                return i
        return None

    # ------------------------------------------------------------ 版面
    def build(self) -> None:
        W = self.W
        pad = {"padx": 8, "pady": 3}
        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        W["title"] = ttk.Label(top, text=app_name(), font=("Microsoft JhengHei UI", 13, "bold"))
        W["title"].pack(side="left")
        lang = ttk.Combobox(top, textvariable=self.v_lang, values=["中文", "English"], width=8, state="readonly")
        lang.pack(side="right")
        lang.bind("<<ComboboxSelected>>", lambda e: self.change_lang())
        W["update"] = ttk.Button(top, command=lambda: self.updater.start())
        W["update"].pack(side="right", padx=4)
        self.updater = updater.UpdateUI(
            self.root,
            updater.Config(repo="bigshop127/Merry-Merge-Assistant", version=VERSION,
                           program_dir=updater.program_dir(__file__), lang=lambda: i18n.LANG),
            is_busy=lambda: self.worker is not None, quit_app=self.on_close, log=self.log, button=W["update"])
        updater.cleanup_old(updater.program_dir(__file__))
        W["subtitle"] = ttk.Label(self.root, foreground="#666")
        W["subtitle"].pack(anchor="w", padx=8)

        dev = ttk.LabelFrame(self.root)
        dev.pack(fill="x", **pad)
        W["dev"] = dev
        srow = ttk.Frame(dev)
        srow.pack(fill="x", padx=6, pady=2)
        for key in ("adb", "screen"):
            W["src_" + key] = ttk.Radiobutton(srow, variable=self.v_source, value=key, command=self.change_source)
            W["src_" + key].pack(side="left", padx=(0, 8))
        self.adb_box = ttk.Frame(dev)
        self.screen_box = ttk.Frame(dev)
        dev_adb = self.adb_box
        row = ttk.Frame(dev_adb)
        row.pack(fill="x", padx=6, pady=2)
        W["inst_lbl"] = ttk.Label(row)
        W["inst_lbl"].pack(side="left")
        inst = ttk.Combobox(row, textvariable=self.v_inst, values=self._inst_labels(), width=30, state="readonly")
        W["inst"] = inst
        inst.pack(side="left", padx=4)
        inst.bind("<<ComboboxSelected>>", lambda e: self.pick_instance())
        row2 = ttk.Frame(dev_adb)
        row2.pack(fill="x", padx=6, pady=2)
        W["serial_lbl"] = ttk.Label(row2)
        W["serial_lbl"].pack(side="left")
        ttk.Entry(row2, textvariable=self.v_serial, width=18).pack(side="left", padx=4)
        row3 = ttk.Frame(dev_adb)
        row3.pack(fill="x", padx=6, pady=2)
        W["test"] = ttk.Button(row3, command=self.test_connection)
        W["test"].pack(side="left")
        W["adb"] = ttk.Button(row3, command=self.enable_adb)
        W["adb"].pack(side="left", padx=4)
        ttk.Label(dev_adb, textvariable=self.v_adb, foreground="#666", wraplength=300).pack(anchor="w", padx=6)

        srow2 = ttk.Frame(self.screen_box)
        srow2.pack(fill="x", padx=6, pady=2)
        W["pick"] = ttk.Button(srow2, command=self.pick_screen)
        W["pick"].pack(side="left")
        W["test2"] = ttk.Button(srow2, command=self.test_connection)
        W["test2"].pack(side="left", padx=4)
        ttk.Label(self.screen_box, textvariable=self.v_region, foreground="#666", wraplength=300).pack(anchor="w", padx=6)
        W["screen_hint"] = ttk.Label(self.screen_box, foreground="#666", wraplength=300)
        W["screen_hint"].pack(anchor="w", padx=6, pady=(0, 2))
        self.apply_source()

        modef = ttk.Frame(self.root)
        modef.pack(fill="x", **pad)
        W["mode_lbl"] = ttk.Label(modef)
        W["mode_lbl"].pack(side="left")
        for key in ("endless", "challenge"):
            W["mode_" + key] = ttk.Radiobutton(modef, variable=self.v_mode, value=key, command=self.change_mode)
            W["mode_" + key].pack(side="left", padx=(4, 0))
        W["mode_hint"] = ttk.Label(self.root, foreground="#666", wraplength=300)
        W["mode_hint"].pack(anchor="w", padx=8)

        opt = ttk.Frame(self.root)
        opt.pack(fill="x", **pad)
        W["games_lbl"] = ttk.Label(opt)
        W["games_lbl"].pack(side="left")
        ttk.Spinbox(opt, from_=1, to=99, textvariable=self.v_games, width=4).pack(side="left", padx=4)
        W["games_unit"] = ttk.Label(opt)
        W["games_unit"].pack(side="left")

        btns = ttk.Frame(self.root)
        btns.pack(fill="x", **pad)
        W["start"] = ttk.Button(btns, command=self.start)
        W["start"].pack(side="left", expand=True, fill="x")
        W["stop"] = ttk.Button(btns, command=self.stop, state="disabled")
        W["stop"].pack(side="left", expand=True, fill="x", padx=(4, 0))

        ttk.Label(self.root, textvariable=self.v_state, font=("Microsoft JhengHei UI", 10, "bold")).pack(anchor="w", padx=8)
        ttk.Label(self.root, textvariable=self.v_info, justify="left").pack(anchor="w", padx=8)

        self.canvas = tk.Canvas(self.root, width=PREVIEW_W, height=328, bg="#280a0a", highlightthickness=0)
        self.canvas.pack(padx=8, pady=4)

        logf = ttk.Frame(self.root)
        logf.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.logbox = tk.Text(logf, height=7, width=44, wrap="word", font=("Microsoft JhengHei UI", 9), state="disabled")
        self.logbox.pack(fill="both", expand=True)

    def retext(self) -> None:
        W = self.W
        self.root.title(f"{app_name()} v{VERSION}")
        W["title"].config(text=app_name())
        W["subtitle"].config(text=tr("自動玩「趣味合合樂」活動", "Auto-player for the Merry Merge event"))
        W["mode_lbl"].config(text=tr("模式：", "Mode:"))
        W["mode_endless"].config(text=tr("無限模式", "Endless"))
        W["mode_challenge"].config(text=tr("挑戰模式", "Challenge"))
        self.refresh_mode_hint()
        W["dev"].config(text=tr("模擬器", "Emulator"))
        W["inst_lbl"].config(text=tr("模擬器：", "Emulator:"))
        W["inst"].config(values=self._inst_labels())
        self.v_inst.set(self._inst_label_for(self.v_serial.get().strip()))
        W["serial_lbl"].config(text=tr("ADB 位址：", "ADB address:"))
        W["test"].config(text=tr("測試連線", "Test connection"))
        W["test2"].config(text=tr("測試畫面", "Test capture"))
        W["src_adb"].config(text=tr("模擬器（ADB，背景）", "Emulator (ADB, background)"))
        W["src_screen"].config(text=tr("圈選畫面（其他模擬器）", "Select screen area (other emulators)"))
        W["pick"].config(text=tr("圈選遊戲畫面", "Select game area"))
        W["screen_hint"].config(text=tr("用滑鼠真的點下去：遊戲視窗不能被蓋住或縮小，執行時滑鼠會被占用，F8 停止。最好是 16:9 橫版、解析度 1280×720 以上。",
                                        "Uses the real mouse: keep the game window uncovered and not minimised; the mouse is busy while running, F8 stops. Best at 16:9 landscape, 1280×720 or larger."))
        self.v_region.set(screen_io.describe(self.cfg.get("screen_region")))
        W["adb"].config(text=tr("開啟 ADB", "Turn on ADB"))
        W["games_lbl"].config(text=tr("玩", "Play"))
        W["games_unit"].config(text=tr("局後停止", "game(s), then stop"))
        W["start"].config(text=tr("▶ 開始", "▶ Start"))
        W["stop"].config(text=tr("■ 停止（F8）", "■ Stop (F8)"))
        W["update"].config(text=tr("檢查更新", "Check for updates"))
        if not self.worker:
            self.v_state.set(tr("待命中", "Idle"))
        self.refresh_adb_hint()

    def refresh_adb_hint(self) -> None:
        try:
            import emulators
            self.v_adb.set(emulators.adb_status_text(emulators.selected(self.v_serial.get().strip(), self.instances)))
        except Exception:  # noqa: BLE001
            self.v_adb.set("")

    def refresh_mode_hint(self) -> None:
        if self.v_mode.get() == "challenge":
            text = tr("挑戰模式：每局 5 分鐘、不耗能量，點左邊「挑戰模式」進遊戲。",
                      "Challenge: 5-minute games, no energy used; enters via “Challenge Mode” on the left.")
        else:
            text = tr("無限模式：每顆扣 10 能量，能量用完就停；還沒解鎖會先自動打挑戰模式解鎖。",
                      "Endless: each drop costs 10 energy, stops when it runs out; unlocks it first via Challenge if needed.")
        self.W["mode_hint"].config(text=text)

    def change_mode(self) -> None:
        self.cfg["mode"] = self.v_mode.get()
        self._save_cfg()
        self.refresh_mode_hint()

    def _mode_name(self) -> str:
        return tr("挑戰模式", "Challenge") if self.v_mode.get() == "challenge" else tr("無限模式", "Endless")

    def _set_mode_enabled(self, on: bool) -> None:
        for key in ("endless", "challenge"):
            self.W["mode_" + key].config(state="normal" if on else "disabled")

    def change_lang(self) -> None:
        lang = "en" if self.v_lang.get() == "English" else "zh"
        i18n.set_lang(lang)
        self.cfg["language"] = lang
        self._save_cfg()
        self.retext()

    # ------------------------------------------------------------ 圈選畫面
    def is_screen(self) -> bool:
        return self.v_source.get() == "screen"

    def apply_source(self) -> None:
        if self.is_screen():
            self.adb_box.pack_forget()
            self.screen_box.pack(fill="x")
        else:
            self.screen_box.pack_forget()
            self.adb_box.pack(fill="x")

    def change_source(self) -> None:
        if self.worker:
            self.v_source.set("screen" if self.cfg.get("source") == "screen" else "adb")
            return
        self.cfg["source"] = self.v_source.get()
        self._save_cfg()
        self.apply_source()
        if self.is_screen() and not screen_io.dpi_is_aware():
            if messagebox.askyesno(app_name(), tr("圈選畫面模式要先重新開啟輔助器才能精準對位（螢幕縮放設定）。現在重開嗎？",
                                                  "Screen-area mode needs a restart to line up exactly (display scaling). Restart now?")):
                self.root.destroy()
                screen_io.relaunch()
            else:
                self.log(tr("請手動關掉再重開輔助器，圈選才會準。", "Please close and reopen the app, otherwise the selection will be off."))

    def pick_screen(self) -> None:
        if self.worker:
            return
        if not screen_io.dpi_is_aware():
            messagebox.showinfo(app_name(), tr("請先關掉輔助器再重開（切到圈選模式後會自動處理）。", "Please close and reopen the app first."))
            return

        def done(region) -> None:
            self.root.deiconify()
            if region:
                self.cfg["screen_region"] = region
                self._save_cfg()
                self.v_region.set(screen_io.describe(region))
                self.log(tr("已圈選遊戲畫面：", "Game area selected: ") + screen_io.describe(region))
        screen_io.pick_region(self.root, done, self.cfg.get("screen_region"))   # 主視窗由它縮到工作列、框完叫回來

    def pick_instance(self) -> None:
        label = self.v_inst.get()
        for i in self.instances:
            if label == i.label:
                self.v_serial.set(i.serial)
        self.refresh_adb_hint()

    # ------------------------------------------------------------ 記錄
    def log(self, msg: str) -> None:
        line = time.strftime("%H:%M:%S ") + msg
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d ") + line + "\n")
        except OSError:
            pass
        if threading.current_thread() is threading.main_thread():
            self._append_log(line)
        else:
            self.q.put(("log", line))

    def _append_log(self, line: str) -> None:
        self.logbox.config(state="normal")
        self.logbox.insert("end", line + "\n")
        n = int(self.logbox.index("end-1c").split(".")[0])
        if n > 300:
            self.logbox.delete("1.0", f"{n - 300}.0")
        self.logbox.see("end")
        self.logbox.config(state="disabled")

    def _save_cfg(self) -> None:
        try:
            save_config(self.cfg)
        except OSError:
            pass

    # ------------------------------------------------------------ 動作
    def _games(self) -> int:
        try:
            return max(1, min(99, int(self.v_games.get())))
        except ValueError:
            return 1

    def _device(self):
        import vision
        if self.is_screen():
            vision.shift_tolerance = vision.SHIFT_SEARCH_PX     # 手拉的框可能歪幾個像素
            return screen_io.ScreenDevice(self.cfg.get("screen_region"))
        vision.shift_tolerance = 0
        from adb_io import AdbDevice
        return AdbDevice(self.v_serial.get().strip() or None)

    def test_connection(self) -> None:
        def job():
            import vision
            try:
                dev = self._device()
                img = dev.screenshot()
                st = vision.screen_state(img)
                names = {"menu": tr("活動主畫面", "event screen"), "playing": tr("遊戲中", "in a game"),
                         "no_energy": tr("能量不足提示", "out-of-energy message"),
                         "result": tr("結算畫面", "result screen"), "confirm": tr("重開確認框", "restart dialog"),
                         "unknown": tr("認不出的畫面（請進到趣味合合樂活動畫面）", "unknown screen (open the Merry Merge event screen)")}
                self.log(tr(f"連線成功：{dev.serial}，畫面 {dev.dev_size[0]}×{dev.dev_size[1]}，目前是「{names[st]}」。",
                            f"Connected: {dev.serial}, {dev.dev_size[0]}×{dev.dev_size[1]}, now on: {names[st]}."))
                if self.is_screen():
                    return
                if dev.serial != self.v_serial.get().strip():
                    self.q.put(("serial", dev.serial))
            except screen_io.ScreenError as e:
                self.log(str(e).replace("screen: ", "", 1))
            except Exception as e:  # noqa: BLE001 — 什麼錯都要顯示給使用者
                self.log(tr(f"連不到模擬器：{e}。請確認模擬器（BlueStacks 或雷電）開著、ADB 已開啟（可按「開啟 ADB」）。",
                            f"Can't reach the emulator: {e}. Make sure the emulator (BlueStacks or LDPlayer) is running and ADB is on (try “Turn on ADB”)."))
        threading.Thread(target=job, daemon=True).start()

    def enable_adb(self) -> None:
        import emulators
        emu = emulators.selected(self.v_serial.get().strip(), self.instances)
        on = emulators.adb_enabled(emu)
        if emu is None or on is None:
            kind = emu.kind if emu else None
            messagebox.showinfo(app_name(), emulators.adb_status_text(emu) + "\n\n" + emulators.manual_hint(kind))
            return
        if on:
            self.log(tr("這台模擬器的 ADB 已經是開的，直接按「測試連線」即可。", "ADB is already on for this emulator. Just press “Test connection”."))
            return
        if self.worker:
            return
        if emulators.needs_close(emu) and not messagebox.askyesno(app_name(), emulators.close_warning(emu)):
            return
        self.v_serial.set(emu.serial)

        def job():
            try:
                ok = emulators.enable_adb(emu, log=self.log)
            except Exception as e:  # noqa: BLE001
                self.log(tr(f"開啟 ADB 失敗：{e}", f"Turning on ADB failed: {e}"))
                ok = False
            self.q.put(("adb_done", ok))
        threading.Thread(target=job, daemon=True).start()

    def start(self) -> None:
        if self.worker:
            return
        from bot import Bot
        self.cfg["serial"] = self.v_serial.get().strip()
        self.cfg["source"] = self.v_source.get()
        if self.is_screen():
            if not screen_io.region_ok(self.cfg.get("screen_region")):
                messagebox.showinfo(app_name(), tr("先按「圈選遊戲畫面」框出遊戲的位置。", "Press “Select game area” first."))
                return
            if not screen_io.dpi_is_aware():
                messagebox.showinfo(app_name(), tr("請先關掉輔助器再重開，圈選才準。", "Please close and reopen the app first."))
                return
        self.cfg["games"] = self._games()
        self.cfg["mode"] = self.v_mode.get()
        self._save_cfg()
        self.stop_event.clear()
        try:
            dev = self._device()
        except screen_io.ScreenError as e:
            messagebox.showinfo(app_name(), str(e).replace("screen: ", "", 1))
            return
        bot = Bot(dev, games=self._games(), mode=self.v_mode.get(), log=self.log, on_status=lambda s: self.q.put(("status", s)),
                  stop=self.stop_event, results_dir=RESULTS_DIR, debug_dir=DEBUG_DIR)

        def job():
            try:
                reason = bot.run()
            except Exception as e:  # noqa: BLE001
                import traceback
                self.log(tr(f"程式出錯停止：{e}", f"Stopped on an error: {e}"))
                try:
                    with open(LOG_PATH, "a", encoding="utf-8") as f:
                        f.write(traceback.format_exc())
                except OSError:
                    pass
                reason = "error"
            self.q.put(("done", reason))

        self.worker = threading.Thread(target=job, daemon=True)
        self.worker.start()
        self.W["start"].config(state="disabled")
        self.W["stop"].config(state="normal")
        self._set_mode_enabled(False)
        self.v_state.set(tr("執行中…", "Running…"))
        self.log(tr(f"開始：{self._mode_name()}，玩 {self._games()} 局。", f"Started: {self._mode_name()}, {self._games()} game(s)."))

    def stop(self) -> None:
        if self.worker:
            self.stop_event.set()
            self.v_state.set(tr("停止中…", "Stopping…"))

    def watch_f8(self) -> None:
        if self.worker and f8_pressed():
            self.log(tr("按了 F8，停止。", "F8 pressed, stopping."))
            self.stop()
        self.root.after(60, self.watch_f8)

    # ------------------------------------------------------------ 背景 → 介面
    def pump(self) -> None:
        latest = None
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    self._append_log(val)
                elif kind == "status":
                    latest = val
                elif kind == "serial":
                    self.v_serial.set(val)
                    self.v_inst.set(self._inst_label_for(val))
                elif kind == "adb_done":
                    self.refresh_adb_hint()
                elif kind == "done":
                    self.worker = None
                    self.W["start"].config(state="normal")
                    self.W["stop"].config(state="disabled")
                    self._set_mode_enabled(True)
                    msg = {"done": tr("完成，已停在結算畫面。", "Done – left on the result screen."),
                           "stopped": tr("已停止。", "Stopped."),
                           "unknown": tr("遇到認不出的畫面，已停手（截圖在 debug 資料夾）。", "Unknown screen – stopped (screenshot in debug)."),
                           "no_ball": tr("一直沒有新球，已停手。", "No new ball – stopped."),
                           "no_response": tr("連續點了都沒反應，已停手（截圖在 debug 資料夾）。", "Taps kept doing nothing – stopped (screenshot in debug)."),
                           "no_energy": tr("能量用完了，已停手（遊戲每 4～5 分鐘才回 10 點＝一顆球）。", "Out of energy – stopped (the game gives back 10 energy, one ball, every 4–5 min)."),
                           "locked": tr("無限模式還沒解鎖（挑戰模式要拿到 3000 分），已停手。", "Endless mode is still locked (needs 3000 points in Challenge mode) – stopped."),
                           "adb": (tr("抓不到遊戲畫面或點不下去（視窗被蓋住、縮小或關掉？），已停止。", "Lost the game window (covered, minimised or closed?) – stopped.")
                                   if self.is_screen() else tr("連不到模擬器，已停止。", "Lost the emulator – stopped.")),
                           "error": tr("程式出錯，已停止（細節在 app_log.txt）。", "Error – stopped (see app_log.txt).")}.get(val, str(val))
                    self.v_state.set(msg)
                    self.log(msg)
        except queue.Empty:
            pass
        if latest is not None:
            self.show_status(latest)
        self.root.after(100, self.pump)

    def show_status(self, st) -> None:
        import vision
        names = {"menu": tr("活動主畫面", "Event screen"), "playing": tr("遊戲中", "Playing"),
                 "no_energy": tr("能量不足", "Out of energy"),
                 "result": tr("結算畫面", "Result screen"), "confirm": tr("重開確認", "Restart dialog"),
                 "unknown": tr("等待畫面…", "Waiting for screen…")}
        if self.worker:
            self.v_state.set(names.get(st.state, st.state))
        lines = [tr(f"第 {min(st.games_done + 1, st.games_total)}／{st.games_total} 局　已放 {st.moves} 顆　{int(st.elapsed // 60)}:{int(st.elapsed % 60):02d}",
                    f"Game {min(st.games_done + 1, st.games_total)}/{st.games_total}   drops {st.moves}   {int(st.elapsed // 60)}:{int(st.elapsed % 60):02d}")]
        if st.cur >= 0:
            lines.append(tr(f"目前：{vision.tier_name(st.cur)}　下一個：{vision.tier_name(st.nxt) if st.nxt >= 0 else '?'}",
                            f"Now: {vision.tier_name(st.cur, 'en')}   Next: {vision.tier_name(st.nxt, 'en') if st.nxt >= 0 else '?'}"))
        if st.max_tier >= 0:
            lines.append(tr(f"最高合到：{vision.tier_name(st.max_tier)}", f"Best ball: {vision.tier_name(st.max_tier, 'en')}"))
        if st.state == "playing" and st.top < vision.WARN_LINE + 60:
            lines.append(tr("⚠ 快碰到警戒線了", "⚠ Close to the warning line"))
        self.v_info.set("\n".join(lines))
        try:
            im = render_preview(st)
            self.preview_img = ImageTk.PhotoImage(im)
            self.canvas.config(height=im.height)
            self.canvas.delete("all")
            self.canvas.create_image(0, 0, anchor="nw", image=self.preview_img)
        except Exception:  # noqa: BLE001 — 預覽畫不出來不影響主流程
            pass

    def on_close(self) -> None:
        self.stop_event.set()
        self.root.destroy()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--autostart", action="store_true", help="開啟後自動按「開始」")
    ap.add_argument("--games", type=int, default=None, help="玩幾局（預設用上次的設定，第一次是 1）")
    ap.add_argument("--mode", choices=("endless", "challenge"), default=None,
                    help="無限模式 endless／挑戰模式 challenge（預設用上次的設定，第一次是無限模式）")
    args = ap.parse_args()
    screen_io.hide_launcher_console()                   # 雙擊 app.py 時多出來的黑色主控台
    if load_config().get("source") == "screen":
        screen_io.enable_dpi_awareness()                # 要在建 Tk 之前
    root = tk.Tk()
    App(root, autostart=args.autostart, games=args.games, mode=args.mode)
    root.mainloop()


if __name__ == "__main__":
    main()
