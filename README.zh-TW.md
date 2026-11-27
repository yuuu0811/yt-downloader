<p align="center">
  <img src="docs/icon.png" width="112" alt="YT Downloader 圖示">
</p>

<h1 align="center">YT Downloader</h1>

<p align="center">
  一個 Windows 小工具：把 YouTube 影片下載成 MP4，或只下載音訊（MP3、M4A、Opus）。貼上網址、選格式與品質，就能下載。
</p>

<p align="center">
  <a href="README.md">English</a> | <b>繁體中文</b>
</p>

<p align="center">
  <img src="docs/screenshot-zh.png" width="36.5%" alt="一般大小的主視窗，所有內容排成一欄">
  <img src="docs/screenshot-zh-wide.png" width="61.5%" alt="放寬後的主視窗，左邊是大預覽圖，右邊是選項">
</p>

## 功能

- 貼上影片網址後，標題、縮圖與長度會自動顯示。
- 影片存成 MP4，解析度從該影片實際提供的選項中挑選。「編碼」決定能選到多高：「相容性優先」只用 H.264，幾乎所有裝置都能播放，但通常最高到 1080p；「畫質優先」不限編碼，可以選到更高的解析度，但部分舊裝置無法播放。
- 音訊可存成 MP3 並選擇位元率，或直接保存原始的 M4A、Opus，不重新編碼。
- 顯示進度、速度與剩餘時間；可以取消，取消後不會留下殘檔。
- 深色與淺色主題，介面有繁體中文與英文。
- 下載核心（yt-dlp）可以在程式內更新，YouTube 改版時不必等本程式出新版。

## 目前狀態

版本 0.1.0。目前還沒有可直接下載的成品，請依下方說明從原始碼執行，或自行打包成可攜資料夾。等內附工具的授權聲明補齊後，會再提供打包好的版本。

## 需求

- Windows 10 以上，64 位元
- Python 3.13
- 約 400 MB 的磁碟空間（放下載來的工具）

## 從原始碼執行

在 PowerShell 中，於專案資料夾執行：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
powershell -ExecutionPolicy Bypass -File scripts\fetch_binaries.ps1
.venv\Scripts\python.exe main.py
```

`fetch_binaries.ps1` 會把固定版本的 yt-dlp、Deno、ffmpeg 下載到 `bin\`，並在使用前比對每個檔案的 SHA-256。這些檔案不在本儲存庫裡。

## 打包成可攜資料夾

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1 -SelfTest
```

成品在 `dist\YTDownloader\`。把整個資料夾複製到任何磁碟、任何位置，執行 `YTDownloader.exe` 即可，不依賴電腦上安裝的其他東西。請放在可寫入的位置（不要放 `Program Files`），因為更新下載核心時會替換資料夾裡的檔案。

`-SelfTest` 會讓打包好的程式實際下載一支測試短片與一個 MP3 來確認成品可用，所以需要網路。

## 測試

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

這會執行離線測試。先設定 `YTDL_NETWORK_TESTS=1` 的話，會加跑真的從 YouTube 下載的測試。

## 為什麼不容易失效

YouTube 經常改版，上個月還能用的下載工具可能突然失效。本程式把 yt-dlp 做成獨立的檔案，可以單獨替換：

- 啟動時會檢查 yt-dlp 有沒有新版，有的話詢問是否更新。
- 視窗底部的「更新核心」隨時可以做同樣的事。
- 讀取或下載失敗、而且查到有新版時，錯誤訊息會直接說明並提供更新。

能這樣更新的只有 yt-dlp。Deno 與 ffmpeg 維持打包當時的版本。

## 限制

- 只支援單一影片，不支援播放清單、直播，以及需要登入才能看的影片。
- YouTube 的 H.264 通常只到 1080p，更高解析度是 VP9 或 AV1，部分舊裝置無法播放。
- YouTube 的音訊來源約 128–160 kbps，MP3 選更高的位元率不會提升音質。
- 程式沒有數位簽章，第一次執行打包版時 Windows 可能會跳出警告。

## 使用的第三方工具

本程式會呼叫下列工具，由 `fetch_binaries.ps1` 下載，各有自己的授權：

- [yt-dlp](https://github.com/yt-dlp/yt-dlp)：實際負責下載
- [Deno](https://github.com/denoland/deno)：yt-dlp 處理 YouTube 時需要的 JavaScript 執行環境
- [FFmpeg](https://ffmpeg.org)：採用 [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds) 的 LGPL 建置，用來合併影音與轉 MP3

介面以 [PySide6](https://doc.qt.io/qtforpython-6/)（Qt for Python）製作，以 [PyInstaller](https://pyinstaller.org) 打包。

## 請負責任地使用

請只下載你有權下載的內容，並遵守各網站的使用條款。本專案與 YouTube、Google 沒有任何關聯。

## 授權

本儲存庫的程式碼以 [MIT 授權](LICENSE) 釋出。上面列出的第三方工具是各自獨立的作品，適用它們自己的授權。
