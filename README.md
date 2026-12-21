# LINE 自動打卡小幫手

Android 手機插上電腦（USB 偵錯已開）就會在指定時段，自動到公司 LINE 官方帳號完成考勤打卡。手機同時充電，也能透過 scrcpy 在電腦上看手機畫面。

## 使用方式

1. 到 [Releases](../../releases) 下載最新的 `LineAutoPunch-win64-版本.zip`，解壓縮到任一資料夾。
2. 手機開啟「USB 偵錯」（教學影片在程式的「教學」分頁）。
3. 執行 `LineAutoPunch.exe`，插上手機，手機上按「允許 USB 偵錯」。
4. 在「時間設定」設定上下班打卡時段與要打卡的星期，按「儲存設定」。
5. 到「其他」分頁按「設為開機自動執行」。

## 功能

- 上下班時段內隨機挑一分鐘自動打卡，並確認 LINE 回覆「打卡成功」
- 定位逾時等狀況會自動從頭重試（最多 3 次，按下「確定打卡」後不重試，避免重複打卡）
- 打卡時段手機沒接上：每 5 分鐘跳出置頂提醒＋提示音，可按「我已打卡」關閉
- 手機接上時自動開啟 scrcpy，讓手機保持清醒不上鎖
- 打卡紀錄寫入 `TYL_Auto.txt`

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
- 推送 `v` 開頭的標籤（例如 `git tag v1.0.0 && git push --tags`），GitHub Actions 會自動打包 EXE、附上最新 scrcpy，並發布到 Releases。
- 推送到 `main` 只會打包，成品在該次 Actions 執行的 Artifacts 下載。
- 每週一自動檢查 scrcpy 有沒有新版，有的話會自動重新打包，並以 `auto-scrcpy-版本` 發布。

scrcpy 採 Apache License 2.0，版權屬 Genymobile 與 Romain Vimont。
