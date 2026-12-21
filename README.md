# LINE 自動打卡小幫手(Android 手機限定)

Android 手機插上電腦（USB 偵錯已開）就會在指定時段，自動到公司 LINE 官方帳號完成考勤打卡。手機同時充電，也能透過 scrcpy 在電腦上操控手機。

## 使用方式

1. 到 [Releases](../../releases) 下載最新的 `LineAutoPunch-版本-win64.zip`，解壓縮到任一資料夾。
2. 手機開啟「USB 偵錯」（教學影片在程式的「教學」分頁）。
3. 執行 `LineAutoPunch.exe`，插上手機，手機上按「允許 USB 偵錯」。
   **每次插上手機後，請先解鎖手機一次。** scrcpy 只能讓手機保持不上鎖，沒辦法幫你解鎖；手機停在鎖定畫面時，程式會跳出提醒，解鎖後提醒自動關閉。解鎖後可以按「📴 關手機螢幕」，手機螢幕會關掉省電，手機不會上鎖，畫面只留在電腦的 scrcpy 視窗（等同在 scrcpy 視窗按 Alt+O）。
4. 在「時間設定」設定上下班打卡時段與要打卡的星期，按「儲存設定」。
5. 到「其他」分頁按「設為開機自動執行」。

## 畫面

**主畫面**：上方可手動打卡、停止打卡、關手機螢幕；「時間設定」分頁設定上下班打卡時段和要打卡的星期；下方是執行紀錄。

![主畫面](docs/main-window.png)

**打卡提醒**：到了打卡時段、手機卻沒有接上電腦時，會跳出置頂提醒（每個時段一天一次）。

- **✔ 我已打卡**：已經用手機自己打過卡，關閉提醒並記錄下來
- **稍後提醒（5 分鐘）**：5 分鐘後再提醒一次
- 直接接上手機：提醒自動關閉，程式接著自動打卡

**解鎖提醒**：手機接上電腦但停在鎖定畫面時，跳出藍色提醒；解鎖後自動關閉，每次接上只提醒一次。

![上下班打卡提醒與解鎖提醒](docs/reminder.png)

## 被 Windows 擋住怎麼辦

**出現「Windows 已保護您的電腦」（SmartScreen）**：EXE 沒有數位簽章，所以發行者會顯示「不明的發行者」。先按「其他資訊」，再按「仍要執行」即可，之後就不會再出現。

![SmartScreen 提示畫面](docs/smartscreen.png)

**被「智慧型應用程式控制」擋住，無法執行**：這是 Windows 11 的功能，會封鎖沒有數位簽章的 EXE，本工具的 EXE 目前沒有簽章。

查看位置：「Windows 安全性」→「應用程式與瀏覽器控制」→「智慧型應用程式控制」。顯示「開啟」或「評估」時 EXE 可能會被擋；顯示「關閉」（如下圖）時 EXE 可以正常執行。

![智慧型應用程式控制設定畫面](docs/smart-app-control.png)

被擋住時請改用原始碼版：

1. 到 [python.org](https://www.python.org/downloads/) 安裝 Python，安裝時勾選「Add python.exe to PATH」。
2. 下載 `LineAutoPunch-版本-python.zip`，解壓縮。
3. 雙擊 `line_punch.pyw` 執行，功能和 EXE 版完全相同。

不建議為了這個工具關閉「智慧型應用程式控制」：關閉後除非重灌 Windows，否則無法再開啟。

## 功能

- 上下班時段內隨機挑一分鐘自動打卡，並確認 LINE 回覆「打卡成功」
- 定位逾時等狀況會自動從頭重試（最多 3 次，按下「確定打卡」後不重試，避免重複打卡）
- 打卡時段手機沒接上：跳出置頂提醒＋提示音（每個時段一天一次，可選稍後 5 分鐘再提醒）
- 手機接上時自動開啟 scrcpy，讓手機保持清醒不上鎖；手機停在鎖定畫面時提醒解鎖
- 用電腦鍵盤直接打字到手機，手機的螢幕小鍵盤不會跳出來（scrcpy 實體鍵盤模式，可在「其他」分頁關閉）。中文輸入用手機的輸入法：第一次使用時，手機會出現「實體鍵盤」設定，選好注音或倉頡等鍵盤配置即可
- 打卡紀錄寫入 `TYL_Auto.txt`
- 防止重複執行：已經開著時再開一次，只會把原本的視窗叫到最前面

## 資料夾內容

| 檔案 | 說明 |
|---|---|
| `LineAutoPunch.exe` | 打卡小幫手 |
| `scrcpy.exe`、`adb.exe` 等 | [scrcpy](https://github.com/Genymobile/scrcpy)（打包時自動下載最新版） |
| `line_punch_config.json` | 設定檔（第一次執行後產生） |
| `TYL_Auto.txt` | 打卡紀錄 |

## 開發

- 主程式：`line_punch.pyw`（Python 3.9+，只用標準函式庫）
- 圖示：`assets/`
- 發布方式：確認 `line_punch.pyw` 沒問題後推送到 `main`，再到 GitHub 的 **Actions →「Build & Release」→「Run workflow」** 手動執行。會自動下載最新 scrcpy、打包 EXE 版與原始碼版，並發布到 Releases。
- 版本號在 `line_punch.pyw` 的 `APP_VERSION`。沒改版本號時會更新同一個 Release 的檔案；改了就建立新的 Release。

scrcpy 採 Apache License 2.0，版權屬 Genymobile 與 Romain Vimont。
