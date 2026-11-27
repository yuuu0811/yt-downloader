<p align="center">
  <img src="docs/icon.png" width="112" alt="YT Downloader icon">
</p>

<h1 align="center">YT Downloader</h1>

<p align="center">
  A small Windows app that downloads a YouTube video as MP4, or just its audio as MP3, M4A or Opus. Paste a link, pick a format and quality, and download.
</p>

<p align="center">
  <b>English</b> | <a href="README.zh-TW.md">繁體中文</a>
</p>

<p align="center">
  <img src="docs/screenshot-en.png" width="36.5%" alt="The main window at its normal size, with everything in one column">
  <img src="docs/screenshot-en-wide.png" width="61.5%" alt="The main window widened, with a large preview on the left and the options on the right">
</p>

## What it does

- Paste a video link and the title, picture and length appear on their own.
- Video as MP4, at a resolution you pick from the ones that video really offers. The codec setting decides how high that list goes: "Most compatible" keeps to H.264, which plays almost everywhere but usually stops at 1080p; "Best quality" allows any codec, so higher resolutions become available, though some older devices cannot play them.
- Audio as MP3 at a bitrate you choose, or the original M4A or Opus without re-encoding.
- Progress, speed and time left, with a cancel button that leaves no partial files behind.
- Light and dark themes, in Traditional Chinese or English.
- The download engine (yt-dlp) can be updated from inside the app, so a change on YouTube's side does not mean waiting for a new version of this app.

## Status

Version 0.1.0. There is no ready-made download yet. For now you run it from source or build the portable folder yourself, as described below. A packaged release will follow once the licence notices for the bundled tools are complete.

## Requirements

- Windows 10 or later, 64-bit
- Python 3.13
- About 400 MB of disk space for the tools it fetches

## Run from source

In PowerShell, from the repository folder:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
powershell -ExecutionPolicy Bypass -File scripts\fetch_binaries.ps1
.venv\Scripts\python.exe main.py
```

`fetch_binaries.ps1` downloads fixed versions of yt-dlp, Deno and ffmpeg into `bin\` and checks each file's SHA-256 before using it. Those files are not part of this repository.

## Build the portable folder

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build.ps1 -SelfTest
```

The result is `dist\YTDownloader\`. Copy that folder anywhere, on any drive, and run `YTDownloader.exe`. It does not rely on anything installed on the machine. Keep it somewhere writable (not `Program Files`), because updating the download engine replaces a file inside it.

`-SelfTest` makes the built app download a short test video and an MP3 to prove the build works, so it needs an internet connection.

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -t .
```

That runs the offline tests. Set `YTDL_NETWORK_TESTS=1` first to also run the ones that really download from YouTube.

## How it keeps working

YouTube changes often, and a downloader that worked last month can stop working. This app keeps yt-dlp as a separate file so it can be replaced on its own:

- At start-up the app checks whether a newer yt-dlp exists and asks whether to update.
- "Update core" at the bottom of the window does the same at any time.
- If a lookup or download fails and a newer yt-dlp exists, the error says so and offers the update.

Only yt-dlp is updated this way. Deno and ffmpeg stay at the versions the app was built with.

## Limits

- Single videos only. Playlists, live streams and videos that need a sign-in are not supported.
- H.264 on YouTube usually stops at 1080p. Higher resolutions use VP9 or AV1, which some older devices cannot play.
- YouTube's audio is about 128–160 kbps, so a higher MP3 bitrate does not improve quality.
- The app is not code-signed, so Windows may show a warning the first time you run a build.

## Third-party tools

The app drives these tools; `fetch_binaries.ps1` downloads them, each under its own licence:

- [yt-dlp](https://github.com/yt-dlp/yt-dlp), which does the downloading
- [Deno](https://github.com/denoland/deno), a JavaScript runtime that yt-dlp needs for YouTube
- [FFmpeg](https://ffmpeg.org), an LGPL build from [BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds), for merging video with audio and for MP3

The interface is built with [PySide6](https://doc.qt.io/qtforpython-6/) (Qt for Python) and packaged with [PyInstaller](https://pyinstaller.org).

## Please use it responsibly

Download only what you have the right to download, and follow the terms of the sites you use. This project is not affiliated with YouTube or Google.

## Licence

The code in this repository is released under the [MIT License](LICENSE). The third-party tools listed above are separate works with their own licences.
