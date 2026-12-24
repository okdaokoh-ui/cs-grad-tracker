# 116 學年度六校資工所考情自動追蹤系統（24H 雲端 + LINE + Windows 桌面彈窗）

專門追蹤 **陽明交大、成大、政大、中央、中興、中山** 資工所（116 學年度碩士班考試入學）的官方公告與重要期限：
- ⏰ **每 12 小時 24H 雲端巡檢**（台灣時間每天 **09:00 & 21:00**），即使電腦關機也照常運作。
- 🎯 **大綱標題 + 點擊看詳情**：自動濃縮重點作為通知標題，點擊直接開啟詳細看板網頁與各校官方原文。
- 🔔 **雙通道通知（不打擾模式）**：只有出現「新公告」或「重要期限倒數（前 3 天、前 1 天、當天）」才會推播：
  - **手機 & 電腦 LINE**：LINE 官方帳號推播 Flex Message 互動卡片（每月 200 則免費額度，遠超所需）。
  - **Windows 原生桌面彈窗**：右下角跳出 Windows Toast 彈窗通知，點擊彈窗或按鈕直接打開詳細資訊網頁（即使電腦關機錯過 09:00，開機後也會自動補彈一次！）。

---

## 追蹤清單（6 校 16 個官方來源）
1. **陽明交大**：招生組碩士班考試入學 JSON、台聯大碩士班 JSON、資工系招生公告
2. **成功大學**：招生組最新公告、碩士班招生、資工系最新消息
3. **政治大學**：招生專區碩士班招生、最新招生公告、資科系最新公告
4. **中央大學**：招生網碩士班考試最新消息、資工系系辦公告
5. **中興大學**：碩士班考試招生網頁、資工系碩博招生公告
6. **中山大學**：碩士班考試入學專頁、資工系公告、資工系新生報到遞補

並內建 **116 學年度六校重要日程倒數提醒**（政大 12/28 審核結果、1/15 政大/中興印准考證、1/20 交大印准考證、各校考場查詢／筆試／放榜／報到日期），可在 `config/deadlines_116.json` 隨時增補。

---

## 快速上線設定（約 5 分鐘完成，全程免費）

### 步驟 1：建立免費 LINE 官方帳號（手機 + 電腦 LINE 推播）
> 註：LINE Notify 已停用，且手機版 Gemini App 不開放外部自動推播 API，因此採用官方免費的 **LINE Messaging API**（每月 200 則免費推播，每天最多 2 則完全夠用）。

1. 前往 [LINE Developers Console](https://developers.line.biz/console/) 用你的 LINE 帳號登入。
2. 建立一個 Provider（名稱隨意，例如 `MyExamTracker`）→ 點選 **Create a Messaging API channel**。
3. 建立完成後，在頻道設定頁找到兩組資訊：
   - **Your user ID**（在 `Basic settings` 最下方，`U` 開頭的長字串）→ 記下來當作 `LINE_USER_ID`。
   - **Channel access token (long-lived)**（在 `Messaging API` 分頁最下方按 **Issue** 產生）→ 記下來當作 `LINE_CHANNEL_ACCESS_TOKEN`。
4. 用手機掃描 `Messaging API` 分頁上的 **QR Code**，將這個機器人加為好友！

### 步驟 2：上傳專案到 GitHub 並開啟 24H 雲端排程
1. 登入 [GitHub](https://github.com/) → 建立一個新 Repository，例如 `cs-grad-tracker`（設為 **Public** 即可免費啟用 GitHub Pages 詳情網頁；你的 LINE Token 會存在加密 Secrets 裡不會外洩）。
2. 將本資料夾所有檔案上傳到該 Repository（可用 GitHub Desktop，或直接在網頁按 `Add file` → `Upload files`，記得包含 `.github/workflows/track.yml`）。
3. **開啟詳細資訊網頁（GitHub Pages）**：
   - 到 Repo 的 **Settings → Pages**
   - Source 選 `Deploy from a branch`，Branch 選 `main`，資料夾選 **`/docs`** → 按 **Save**。
   - 記下產生的網址：`https://<你的GitHub帳號>.github.io/cs-grad-tracker/`
4. **填入 LINE 金鑰（Secrets）**：
   - 到 Repo 的 **Settings → Secrets and variables → Actions → Secrets**，按 `New repository secret` 新增：
     - `LINE_CHANNEL_ACCESS_TOKEN`：貼上步驟 1 的 Channel access token
     - `LINE_USER_ID`：貼上步驟 1 的 User ID
     - *(選配)* `GEMINI_API_KEY`：若你有免費的 [Google AI Studio Key](https://aistudio.google.com/apikey)，填進去就能由 Gemini 幫你潤飾更口語的行動大綱；不填也能正常運作！
5. **手動測試雲端推播**：
   - 到 Repo 的 **Actions** 分頁 → 點左側 `116 資工所考情每 12 小時自動追蹤` → 右上角 **Run workflow** → 將 `強制發送一次測試通知` 選為 **`true`** → 按 **Run workflow**。
   - 約 20 秒後你的手機與電腦 LINE 就會跳出卡片通知，點進去就能看到完整詳情網頁！

### 步驟 3：在你的 Windows 電腦啟用原生桌面彈窗通知
開啟 PowerShell，執行安裝腳本並填入你的 GitHub Pages `latest.json` 網址：

```powershell
powershell -ExecutionPolicy Bypass -File "C:\Users\berni\.gemini\antigravity\scratch\cs-grad-tracker\windows\install_windows_notifier.ps1" -FeedUrl "https://<你的GitHub帳號>.github.io/cs-grad-tracker/latest.json"
```

之後你的電腦在**開機登入時**與**每 30 分鐘**會靜默檢查一次雲端更新（完全不會跳黑窗），只要雲端有新公告或期限倒數，就會立刻在 Windows 右下角彈出原生通知，**點彈窗就能直接打開瀏覽器看詳細資訊**！
