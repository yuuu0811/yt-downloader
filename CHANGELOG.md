# Changelog

Notable changes to this project, newest first. Versions follow `MAJOR.MINOR.PATCH`.

## 0.1.0

First version, with a packaged download: a zip that holds the app together with yt-dlp 2026.11.23, Deno 2.9.8 and FFmpeg n8.1.3. Unzip and run; nothing to install.

- The download carries the licence texts of everything inside it and a `THIRD_PARTY_NOTICES.md` that says where each part came from. The FFmpeg source is attached to the release.

- Download a single YouTube video as MP4, or its audio as MP3, M4A or Opus.
- Quality list taken from the formats the video really offers, with a "most compatible" (H.264) and a "best quality" mode.
- Progress, speed, time left and cancel.
- Light and dark themes; Traditional Chinese and English.
- One column in a small window, two in a wide one.
- yt-dlp kept as a separate file that the app can update; a check for a newer one at start-up, and a recommendation to update when a lookup or download fails with an outdated one.
- A check at start-up for a newer release of the app itself. It only tells you and links to the release page.
- Scripts to fetch pinned, hash-checked tools and to build a portable folder that tests itself.
