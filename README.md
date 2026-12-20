# 趣味合合樂輔助器／Merry Merge Assistant

**中文** | [English](#english)

「趣味合合樂」的自動遊玩輔助器（英文名稱 **Merry Merge Assistant**，面板切到 English 時顯示這個名字；Windows＋BlueStacks 5／雷電模擬器），**無限模式、挑戰模式都能玩**（開始前在面板上選）。
它會看模擬器畫面、認出棋盤上的每一顆球和「下一個」，決定放在哪裡再點下去，能量用完（或這一局結束）就停。

![棋盤預覽：彩色圈＝認到的球，紅線＝這一手要放的位置，黃線＝警戒線](docs/preview.png)

- **背景操控**：透過模擬器的 ADB 操作，不搶你的滑鼠；模擬器被別的視窗蓋住也照跑
- **放球演算法**：認出棋盤上每一顆球，對每個位置算「會不會合成、會不會壓住小球、會堆多高」，再把「下一個」也算進來做兩步預判；**後期**（球堆到離警戒線不遠時）會等盤面停穩再放、改成保守往低處放，避免疊到警戒線提早結束。電腦很忙時也跑得動（v1.4.2 起認棋盤快約 3 倍）
- **選模式**：面板上「模式：無限模式／挑戰模式」（預設無限模式，會記住上次的選擇）
  - 無限模式：從右邊「無限模式」進遊戲，每顆扣能量，能量用完就停
  - 挑戰模式：從左邊「挑戰模式」進遊戲，每局 5 分鐘、不耗能量，結算後照設定的局數「再來一次」
- **只點該點的地方**：選的那個模式按鈕、棋盤、「再來一次」、「確定」（含「能量不足」提示框的確定）
- **（選無限模式時）還沒解鎖會自動解鎖**：新帳號的「無限模式」按鈕是灰的，要先在「挑戰模式」拿到 3000 分。輔助器看到灰色按鈕會先說明，再自動打挑戰模式（不算進局數），解鎖後回去玩無限模式；只有這時候才會點「挑戰模式」和結算的「退出遊戲」
- **繁體中文、英文版遊戲都認得**（英文版活動叫「Merry Merge」）
- **無限模式每放一顆扣 10 能量**：能量用完遊戲會跳「能量不足！」，輔助器會按確定關掉提示框、停手（遊戲大約每 4～5 分鐘才回 10 點）
- **預設玩 1 局就停**，可以設定連續玩幾局（1–99）
- **F8 緊急停止**（不用切到輔助器視窗）
- 中文／English 介面

## 需要什麼
- Windows 10／11
- [BlueStacks 5](https://www.bluestacks.com/) 或[雷電模擬器](https://www.ldplayer.tw/)（LDPlayer 9／14），遊戲解析度建議 1280×720（其他 16:9 會自動換算；雷電 1600×900 中英文版遊戲都整局實測過）
- [Python 3.9 以上](https://www.python.org/downloads/)（安裝時勾選 **Add Python to PATH**）

## 下載免安裝版（不用裝 Python）
到 [Releases](https://github.com/bigshop127/Merry-Merge-Assistant/releases/latest) 下載 `MerryMergeAssistant_Chinese.zip`（中文介面）或 `MerryMergeAssistant_English.zip`（英文介面），解壓縮後直接開 exe。設定與紀錄存在 exe 旁邊；按面板上的「檢查更新」會自動換成新版。其餘使用方式一樣。想跑原始碼才需要看下面的安裝。

## 安裝（原始碼版）
1. 在這個頁面按綠色的 **Code → Download ZIP**按綠色的 **Code → Download ZIP**，解壓縮到任何資料夾（或 `git clone`）。
2. 對 `tools\launch.ps1` 按右鍵 → **用 PowerShell 執行**。第一次會自動安裝需要的套件（numpy、pillow）。
   - 想放桌面捷徑：建立捷徑，目標填 `powershell -ExecutionPolicy Bypass -WindowStyle Hidden -File "<解壓縮的資料夾>\tools\launch.ps1"`。
   - 也可以直接在資料夾裡執行 `python app.py`。

## 授權 ADB（第一次要做一次）
輔助器是透過 **ADB（Android 偵錯橋）** 看畫面和點擊的，BlueStacks／雷電預設都是關的。BlueStacks 照下面兩種方法擇一；雷電見下面「用雷電模擬器」。

### 方法 A：讓輔助器幫你開（最簡單）
1. 開啟輔助器，在「模擬器」下拉選單選你的 BlueStacks；下面如果顯示「BlueStacks 的 ADB：關閉中」，按 **「開啟 ADB」**。
2. 如果 BlueStacks 開著，會先問你要不要關掉——**模擬器裡正在玩的東西會被關掉**，確定後輔助器會：
   關閉 BlueStacks → 把設定檔 `C:\ProgramData\BlueStacks_nxt\bluestacks.conf` 裡的 `bst.enable_adb_access` 改成 `"1"`（改之前自動備份成 `bluestacks.conf.bak-時間`）→ 重新開啟你選的那個模擬器。
3. 模擬器開好後按 **「測試連線」**，看到「連線成功」就完成了。

> 只改那一行，其他設定都不動。想還原就把備份檔改回 `bluestacks.conf`（BlueStacks 要先關掉）。

### 方法 B：自己在 BlueStacks 裡開
1. 打開 BlueStacks 右側的 **⚙ 設定**。
2. 左邊選 **「進階」**，打開 **「Android 偵錯橋（ADB）」**，下面會顯示位址，例如 `127.0.0.1:5555`。
3. 回到輔助器按 **「測試連線」**。

不用另外安裝 adb：輔助器會自動使用 BlueStacks 附的 `HD-Adb.exe`。
**多開**：面板上的「模擬器」下拉選單會列出每一個 BlueStacks 和雷電模擬器和它的 ADB 位址（BlueStacks「1」通常是 `127.0.0.1:5555`、「2」是 `127.0.0.1:5565`；雷電第 1 台是 `127.0.0.2:5555`），選你玩遊戲的那一個。

### 用雷電模擬器（LDPlayer 9／14）
雷電也可以用，ADB 的開法跟 BlueStacks 不一樣，二選一：
- **按面板的「開啟 ADB」**（先在「模擬器」下拉選單選雷電那台）：輔助器會關掉那台雷電 → 把 `vms\config\leidian<編號>.config` 裡的 `basicSettings.adbDebug` 改成 `1`（改之前自動備份成 `.bak-時間`）→ 重新開啟。**那台雷電裡正在玩的東西會被關掉**，其他雷電多開不受影響。
- **自己開**：雷電右邊工具列 **⚙ 設定 → 其他設定 → ADB 調試**，選 **「開啟本地連接」** → 儲存 → 重開雷電。

位址：第 1 台是 **`127.0.0.2:5555`**（多開的第 2 台 `127.0.0.2:5557`、第 3 台 `5559`…）。故意用 `127.0.0.2`，是為了跟 BlueStacks「1」的 `127.0.0.1:5555` 錯開——兩個模擬器同時開也不會連錯台；只開雷電時，預設的 `127.0.0.1:5555` 也連得到它。解析度用 16:9（1280×720 或 1600×900）。沒裝 Platform-Tools／BlueStacks 也不用另外裝 adb，會用雷電附的 `adb.exe`。
> 雷電 14 上已實測：打開 ADB、連線、截圖、觸控格式，中文版、英文版遊戲的無限／挑戰模式都整局跑過。雷電打開「本地連接」後 ADB 埠會開在整台電腦上，在公共 Wi-Fi 等不信任的網路上，用完可以把 ADB 調試關掉。

### 沒有 ADB 的模擬器：圈選畫面模式（v1.7.0）
用 MuMu、夜神、Google Play Games、手機投屏（scrcpy）等**沒有 ADB 的**畫面時，面板「模擬器」框上方切到 **「圈選畫面（其他模擬器）」**：
1. 第一次切換會請你**重開輔助器一次**（為了讓螢幕縮放對位準確）。
2. 按 **「圈選遊戲畫面」**，整個桌面會變暗，拖曳框出**遊戲畫面本身**（不含模擬器工具列、邊框，最好是 16:9 橫版、1280×720 以上），確認預覽、按「確定」。
3. 按「測試畫面」確認看得到，再照平常按「開始」。
注意：這個模式是**用真滑鼠點**的——遊戲視窗不能被別的視窗蓋住、不能縮到最小，執行時你的滑鼠會被占用（**F8 緊急停止**）。輔助器認得到那個視窗的話會鎖定它，之後把視窗搬到別處也會跟著走；改視窗大小要重新圈選。

## 使用方法
1. 在模擬器裡進到「趣味合合樂」活動畫面（看得到左邊「挑戰模式」、右邊「無限模式」那一頁），或已經在棋盤裡也可以：是選的那個模式就接著玩那一局；是**另一個模式**的棋盤／結算畫面，會先按左上返回→「離開遊戲」／「不玩了」（或結算的「退出遊戲」）回活動畫面，再進選的模式（無限模式的進度遊戲會自己存；挑戰模式中途離開那一局會放棄，不扣東西）。
2. 選「模式」：**無限模式**或**挑戰模式**；設定「玩 __ 局後停止」（預設 1）。
3. 按 **▶ 開始**。
   - 無限模式：自己點右邊「無限模式」進遊戲、放球，能量用完（跳「能量不足！」）就關掉提示框停手；球疊到警戒線而結束時停在結算畫面。
   - 挑戰模式：自己點左邊「挑戰模式」進遊戲、放球，5 分鐘到或疊到警戒線就結算；還沒玩滿局數就按「再來一次」，玩滿就停在結算畫面。
4. 想中途停：按 **■ 停止** 或鍵盤 **F8**。

面板會顯示目前／下一顆球、已放幾顆、最高合到哪一階、快碰到警戒線時的警告，還有棋盤預覽。

## 更新
按面板上的 **「檢查更新」**：有新版會列出更新內容，按「是」就自動下載、安裝並重新開啟。你的設定（`config.json`）和紀錄都會保留；新版開好後，舊版（被換掉的舊檔、新版已經不用的檔）會自動刪除；萬一更新沒做完，舊檔會留在 `backup\update_…\` 裡不刪。輔助器執行中不能更新，要先停止。
- 用 `git clone` 下載的：用 git 更新到 GitHub 最新版（本機改過程式檔就不會自動更新，會告訴你原因）
- 用 **Download ZIP** 下載的：GitHub 上版本號比較新時，下載最新的原始碼蓋過去
- 需要網路連到 GitHub。

## 檔案
| 檔案／資料夾 | 內容 |
|---|---|
| `config.json` | 你的設定（ADB 位址、局數、語言） |
| `app_log.txt` | 執行記錄 |
| `results\` | 每一局的結算截圖 |
| `debug\` | 輔助器停手時的畫面（回報問題時附上） |

## 常見問題
- **「連不到模擬器」**：模擬器沒開、ADB 沒打開（見上面「授權 ADB」），或多開時選錯模擬器。
- **按開始後一直「等待畫面」然後停手**：目前不在「趣味合合樂」（英文版「Merry Merge」）的畫面。先在遊戲裡進到活動頁面。目前只認得繁體中文和英文版遊戲。
- **分數**：策略還在改進中。實測（BlueStacks 1280×720）：挑戰模式一局 5 分鐘約 145–180 顆、3500–7300 分（最高 7294）；無限模式一管滿能量（約 110 顆）5400 分左右。同一台電腦同時開很多模擬器或遊戲時會慢一點、分數低一點。
- **停在「能量不足」**：正常，等能量回復再按開始就會接著玩。
- **其他模擬器**：BlueStacks 5、雷電 14 完整測過；MuMu、夜神等理論上只要有 ADB、解析度 16:9 就能用（ADB 位址自己填），但沒測過。

開發與遊戲規律紀錄見 [DEVELOPMENT.md](DEVELOPMENT.md)。

---

<a id="english"></a>
# Merry Merge Assistant (English)

**Merry Merge Assistant** (Chinese name: 趣味合合樂輔助器) is an auto-player for the “Merry Merge” (趣味合合樂) event, for Windows + BlueStacks 5 / LDPlayer. **It plays Endless or Challenge mode** – pick one on the panel before you start.
It reads the emulator screen, recognises every ball on the board and the “Next” ball, picks where to drop, taps, and stops when the energy runs out (or the game ends).

- **Runs in the background** through the emulator's ADB – your mouse stays free and the emulator can be covered
- **Drop algorithm**: it recognises every ball on the board and scores each position (will it merge, will it bury a smaller ball, how high will the pile get), with a two-step look-ahead using the “Next” ball. **Late in a game** (pile close to the warning line) it waits for the board to settle and plays safe, low drops so the game doesn't end early at the line. Still quick on a busy PC (board recognition ~3× faster since v1.4.2)
- **Choose the mode**: “Mode: Endless / Challenge” on the panel (Endless by default; your last choice is remembered)
  - Endless: enters via “Endless Mode” on the right; each drop costs energy and it stops when the energy runs out
  - Challenge: enters via “Challenge Mode” on the left; 5-minute games, no energy, and it presses “Play again” until your number of games is reached
- **Taps only what it needs**: the chosen mode's button, the board, “Play again” and “OK” (including the OK on the out-of-energy message)
- **Unlocks Endless mode for you** (when Endless is chosen): on a new account the “Endless Mode” button is grey until you score 3000 in Challenge mode. The app spots the grey button, tells you, plays Challenge mode (not counted as your games) and switches to Endless once it opens. Only then does it tap “Challenge Mode” and the result screen's exit button
- **Works with the English and Traditional Chinese game**
- **Each drop costs 10 energy in Endless mode**: when it runs out the game shows an out-of-energy message; the app taps OK to close it and stops (the game gives back 10 energy about every 4–5 minutes).
- **Plays 1 game by default**; you can set 1–99 games in a row
- **F8 = emergency stop** (works without switching to the app)
- Chinese / English interface

## Requirements
- Windows 10/11
- [BlueStacks 5](https://www.bluestacks.com/) or [LDPlayer](https://www.ldplayer.net/) (9 / 14), game resolution 1280×720 recommended (other 16:9 sizes are scaled; LDPlayer at 1600×900 fully tested with both the English and Chinese game)
- [Python 3.9+](https://www.python.org/downloads/) (tick **Add Python to PATH** when installing)

## Download the no-install version (no Python needed)
Get `MerryMergeAssistant_English.zip` (English UI) or `MerryMergeAssistant_Chinese.zip` (Chinese UI) from [Releases](https://github.com/bigshop127/Merry-Merge-Assistant/releases/latest), unzip, and run the exe. Settings and logs are kept next to the exe; the panel's "Check for updates" swaps in new versions. Everything else works the same. You only need the steps below to run from source.

## Install (from source)
1. Click **Code → Download ZIP** on this page and unzip anywhere (or `git clone`).
2. Right-click `tools\launch.ps1` → **Run with PowerShell**. The first run installs numpy and pillow.
   - Desktop shortcut target: `powershell -ExecutionPolicy Bypass -WindowStyle Hidden -File "<folder>\tools\launch.ps1"`.
   - Or run `python app.py` in the folder.

## Allow ADB (once)
The app sees and taps through **ADB (Android Debug Bridge)**, which BlueStacks and LDPlayer turn off by default. For BlueStacks pick one of the options below; for LDPlayer see “Using LDPlayer”.

### Option A: let the app turn it on
1. Pick your BlueStacks in the “Emulator” drop-down. If it says “BlueStacks ADB: off”, press **“Turn on ADB”**.
2. If BlueStacks is running it asks first – **whatever is running in the emulator will be closed**. Then it
   closes BlueStacks → sets `bst.enable_adb_access` to `"1"` in `C:\ProgramData\BlueStacks_nxt\bluestacks.conf` (backed up first as `bluestacks.conf.bak-<time>`) → starts the selected instance again.
3. When the emulator is up, press **“Test connection”**.

> Only that one line changes. To undo, close BlueStacks and rename the backup back to `bluestacks.conf`.

### Option B: turn it on in BlueStacks
1. Open BlueStacks **⚙ Settings**.
2. Choose **Advanced** and turn on **Android Debug Bridge (ADB)**. It shows an address such as `127.0.0.1:5555`.
3. Press **“Test connection”** in the app.

No separate adb install is needed: the app uses BlueStacks' own `HD-Adb.exe`.
**Several instances**: the “Emulator” drop-down lists every BlueStacks and LDPlayer instance with its ADB address (BlueStacks “1” is usually `127.0.0.1:5555`, “2” is `127.0.0.1:5565`; the first LDPlayer is `127.0.0.2:5555`). Pick the one running the game.

### Using LDPlayer (LDPlayer 9 / 14)
LDPlayer works too. Its ADB switch is different from BlueStacks'; pick one:
- **Press “Turn on ADB” on the panel** (pick the LDPlayer instance in the “Emulator” drop-down first): the app closes that LDPlayer instance → sets `basicSettings.adbDebug` to `1` in `vms\config\leidian<number>.config` (backed up first as `.bak-<time>`) → starts it again. **Whatever is running in that instance will be closed**; other LDPlayer instances are not touched.
- **Do it yourself**: LDPlayer right toolbar **⚙ Settings → Other settings → ADB debugging**, choose **“Open local connection”** → save → restart LDPlayer.

Address: the first instance is **`127.0.0.2:5555`** (second `127.0.0.2:5557`, third `5559`, …). `127.0.0.2` is used on purpose so it never collides with BlueStacks “1” at `127.0.0.1:5555` – both emulators can run at the same time; with only LDPlayer running, the default `127.0.0.1:5555` reaches it too. Use a 16:9 resolution (1280×720 or 1600×900). No separate adb install needed: without Platform-Tools/BlueStacks it uses LDPlayer's own `adb.exe`.
> Tested on LDPlayer 14: turning ADB on, connecting, screenshots and the touch format, plus full Endless/Challenge games in both the English and Chinese game. With “local connection” on, LDPlayer opens its ADB port on the whole PC; on untrusted networks (public Wi-Fi) you can turn ADB debugging off when you're done.

### Emulators without ADB: select-screen-area mode (v1.7.0)
For MuMu, Nox, Google Play Games, phone mirroring (scrcpy) and anything else **without ADB**, switch the “Emulator” box at the top to **“Select screen area (other emulators)”**:
1. The first time you switch, the app asks you to **restart it once** (so display scaling lines up exactly).
2. Press **“Select game area”**: the desktop dims; drag a box around **the game picture itself** (no emulator toolbar or border; ideally 16:9 landscape, 1280×720 or larger), check the preview and press OK.
3. Press “Test capture” to check it sees the game, then press Start as usual.
Note: this mode **clicks with the real mouse** – the game window must not be covered or minimised, and your mouse is busy while it runs (**F8 stops it**). If the app can identify the window it locks onto it and follows it when you move it; if you resize it, select the area again.

## How to use
1. In the emulator, open the Merry Merge event screen (the page with “Challenge Mode” on the left and “Endless Mode” on the right). Being on a board already is fine too: if it's the mode you picked it carries on with that game; if it's the **other** mode's board or result screen, it first taps Back → the red “Leave Game”/quit button (or “Exit Game” on the result screen) to get back to the event screen, then enters the mode you picked (the game saves Endless progress itself; leaving a Challenge round abandons it, which costs nothing).
2. Pick the **Mode** (Endless or Challenge) and set “Play __ game(s), then stop” (default 1).
3. Press **▶ Start**.
   - Endless: it taps “Endless”, plays, and stops when the energy runs out (closing the message) or on the result screen if the balls reach the warning line.
   - Challenge: it taps “Challenge”, plays until time is up or the warning line is reached, presses “Play again” until your number of games is done, then stays on the result screen.
4. To stop early: **■ Stop** or **F8**.

## Updating
Press **“Check for updates”** on the panel. If there is a new version it shows what's new; answer Yes and it downloads, installs and restarts by itself. Your settings (`config.json`) and logs are kept; Once the new version is running, the old version (replaced files and files the new version no longer uses) is deleted automatically; if an update doesn't finish, the old files stay in `backup\update_…\`. Stop the assistant before updating.
- Downloaded with `git clone`: updates with git to the latest GitHub version (if you changed program files it won't, and tells you why)
- Downloaded with **Download ZIP**: when GitHub has a newer version number, it downloads the latest source over it
- Needs an internet connection to GitHub.

## Files
| File / folder | What |
|---|---|
| `config.json` | Your settings |
| `app_log.txt` | Log |
| `results\` | Result screenshot of every game |
| `debug\` | Screen at the moment the app stopped by itself (attach when reporting a problem) |

## Troubleshooting
- **“Can't reach the emulator”**: the emulator isn't running, ADB is off (see “Allow ADB”), or the wrong instance is selected.
- **Keeps “waiting for screen” and stops**: you're not on the Merry Merge screens. Open the event page in the game first. Only the English and Traditional Chinese game are recognised.
- **Scores**: the strategy is still improving. Measured (BlueStacks 1280×720): Challenge mode about 145–180 drops and 3,500–7,300 points per 5-minute game (best 7,294); Endless mode about 5,400 points per full energy bar (~110 drops). A busy PC (many emulators or games at once) is a bit slower and scores a bit lower.
- **Other emulators**: BlueStacks 5 and LDPlayer 14 are fully tested; MuMu, Nox and others should work in theory with ADB and a 16:9 screen (type the ADB address), but are untested.

Developer notes and game rules: [DEVELOPMENT.md](DEVELOPMENT.md) (Chinese).
