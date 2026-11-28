# Third-party notices

YT Downloader's own code is released under the MIT License (see `LICENSE`).

The packaged download, the zip on the [Releases page](https://github.com/yuuu0811/yt-downloader/releases), also contains software from other projects. This file lists each one: what it is, which licence it is under, and where its source code can be had. The licence texts are in the `licenses` folder, both in the download and in this repository.

This describes **YT Downloader 0.1.0**. A checkout of the source code contains none of these programs; `scripts\fetch_binaries.ps1` downloads them.

The list was put together carefully from what each project publishes about itself. It is not legal advice.

## Programs in `bin\`

YT Downloader starts these as separate programs. It is not linked with any of them.

### yt-dlp 2026.11.23

- **Files:** `bin\yt-dlp.exe`
- **What it does:** reads video information and downloads.
- **Where it came from:** the official Windows executable, unmodified:
  <https://github.com/yt-dlp/yt-dlp/releases/download/2026.11.23/yt-dlp.exe>
  (SHA-256 `622ed48023cac1daa52a3bf3a6ac38f03514de214b5f0fa069389fd0f6d17e5c`)
- **Licence:** yt-dlp itself is under the Unlicense, in `licenses\yt-dlp\LICENSE`.
- **Components inside the executable:** the executable is a self-contained bundle that includes Python and a number of libraries under their own licences, some of them copyleft (mutagen, for example, is under GPL-2.0-or-later). The yt-dlp project lists every one with its licence text in `licenses\yt-dlp\THIRD_PARTY_LICENSES.txt`. The top of that file also says how to get their source code: from the original projects, or, failing that, from the yt-dlp maintainers at the address given there.
- **Source code:** <https://github.com/yt-dlp/yt-dlp/tree/2026.11.23>
- **After an update:** "Update core" in the app replaces this file with a newer official yt-dlp release. This section and the two licence files describe the version that shipped. For a newer one, see `LICENSE` and `THIRD_PARTY_LICENSES.txt` at that release's tag in the yt-dlp repository.

### Deno 2.9.8

- **Files:** `bin\deno.exe`
- **What it does:** runs the JavaScript that yt-dlp needs for YouTube.
- **Where it came from:** the official release archive, unmodified:
  <https://github.com/denoland/deno/releases/download/v2.9.8/deno-x86_64-pc-windows-msvc.zip>
  (SHA-256 of the zip `cba84b26e0df5ae7f74fc66b86a95b866872a86292ebd84fa1e959927edd93bf`)
- **Licence:** MIT, in `licenses\deno\LICENSE.md`.
- **Components inside the executable:** Deno is built from the V8 JavaScript engine and many other open-source components, each under its own licence. The Deno project does not publish a combined list with its releases; the source tree at the tag below, with its `Cargo.lock`, identifies them.
- **Source code:** <https://github.com/denoland/deno/tree/v2.9.8>

### FFmpeg n8.1.3-27-g8dca1586f4

This software uses code of [FFmpeg](https://ffmpeg.org) licensed under the [LGPL version 3](https://www.gnu.org/licenses/lgpl-3.0.html) or later, and its source can be downloaded from [the release page](https://github.com/yuuu0811/yt-downloader/releases/tag/v0.1.0).

- **Files:** `bin\ffmpeg.exe`, `bin\ffprobe.exe`, `bin\avcodec-62.dll`, `bin\avdevice-62.dll`, `bin\avfilter-11.dll`, `bin\avformat-62.dll`, `bin\avutil-60.dll`, `bin\swresample-6.dll`, `bin\swscale-9.dll`
- **What it does:** joins the video and audio that yt-dlp downloads, and converts audio to MP3.
- **Where it came from:** a build published by the BtbN/FFmpeg-Builds project, unmodified and with its file names unchanged:
  <https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-10-31-12-59/ffmpeg-n8.1.3-27-g8dca1586f4-win64-lgpl-shared-8.1.zip>
  (SHA-256 of the zip `5cef7bc48e513f3cee7c881e8b2999d835541edb1846c3e89443a67f8f8556ab`). `ffplay.exe` from that archive is not included.
- **Licence:** GNU Lesser General Public License, version 3 or later. This build was configured with `--enable-version3` and without `--enable-gpl` or `--enable-nonfree`.
  - `licenses\ffmpeg\COPYING.LGPLv3` is the LGPL version 3.
  - `licenses\ffmpeg\COPYING.GPLv3` is the GPL version 3, which the LGPL version 3 builds on and refers to.
  - `licenses\ffmpeg\LICENSE.md` is FFmpeg's own explanation of its licensing.
  - `licenses\ffmpeg\LICENSE.txt` is the licence file that came inside the build archive.
- **Source code:** attached to the YT Downloader release, next to the download:
  - `ffmpeg-n8.1.3-27-g8dca1586f4-source.tar.gz` is the FFmpeg source at exactly the commit this build was made from, `8dca1586f468bfcbb78ae3ed618af1361d9f140a`
    (SHA-256 `5ce832c43ca0a336c747db9dcd448655c64c25e33cb9868e1cc5b24abb04dbaa`).
  - `FFmpeg-Builds-autobuild-2026-10-31-12-59-build-scripts.tar.gz` is the build project's scripts at the commit tagged for this build, `5031c6f1082414e53688d39e521849905071070d`
    (SHA-256 `3d82bbb1dd436116034bb4d945245e5550dff0d89db0094e9af90382527c2c17`). For every library compiled into FFmpeg, these scripts record the repository and the exact commit it was built from, and they contain the patches the build applies.
  - The same two archives can be had from their origins: <https://github.com/FFmpeg/FFmpeg/tree/8dca1586f468bfcbb78ae3ed618af1361d9f140a> and <https://github.com/BtbN/FFmpeg-Builds/tree/autobuild-2026-10-31-12-59>.
- **Libraries compiled in:** the build includes these external libraries, each under its own licence, and some of them, LAME for one, under the LGPL as well: libiconv, zlib, libxml2, libvmaf, fontconfig, HarfBuzz, FreeType, FriBidi, Little CMS 2, Vulkan, shaderc, dav1d, libvorbis, rav1e, librsvg, GMP, liblzma, LCEVC decoder, OpenCL, AMF, libaom, Chromaprint, nv-codec-headers, Game Music Emu, Kvazaar, aribb24, libaribcaption, libass, libbluray, libjxl, LAME, Opus, libplacebo, librist, libssh, Theora, libvpx, libwebp, ZeroMQ, LV2, libvpl, OpenAL, OpenAPV, OpenCORE AMR, OpenH264, OpenJPEG, libopenmpt, SDL 2, Snappy, SoX Resampler, SRT, SVT-AV1, TwoLAME, uavs3d, VA-API, VapourSynth, VVenC, zimg and zvbi. The build-scripts archive says where each one's source is.
- **How it was built:** this is what `ffmpeg -version` reports.

  ```
  ffmpeg version n8.1.3-27-g8dca1586f4-20261031
  built with gcc 16.2.0 (crosstool-NG 1.29.0.7_b1a94f6)
  configuration: --prefix=/ffbuild/prefix --pkg-config-flags=--static --pkg-config=pkg-config --cross-prefix=x86_64-w64-mingw32- --arch=x86_64 --target-os=mingw32 --enable-version3 --disable-debug --enable-shared --disable-static --disable-w32threads --enable-pthreads --enable-iconv --enable-zlib --enable-libxml2 --enable-libvmaf --enable-fontconfig --enable-libharfbuzz --enable-libfreetype --enable-libfribidi --enable-lcms2 --enable-vulkan --enable-libshaderc --enable-libdav1d --enable-libvorbis --enable-librav1e --enable-librsvg --disable-libxcb --disable-xlib --disable-libpulse --enable-gmp --enable-lzma --enable-liblcevc-dec --enable-opencl --enable-amf --enable-libaom --disable-avisynth --enable-chromaprint --disable-libdavs2 --disable-libdvdread --disable-libdvdnav --disable-libfdk-aac --enable-ffnvcodec --enable-cuda-llvm --disable-frei0r --enable-libgme --enable-libkvazaar --enable-libaribb24 --enable-libaribcaption --enable-libass --enable-libbluray --enable-libjxl --enable-libmp3lame --enable-libopus --enable-libplacebo --enable-librist --enable-libssh --enable-libtheora --enable-libvpx --enable-libwebp --enable-libzmq --enable-lv2 --enable-libvpl --enable-openal --enable-liboapv --enable-libopencore-amrnb --enable-libopencore-amrwb --enable-libopenh264 --enable-libopenjpeg --enable-libopenmpt --disable-librubberband --enable-schannel --enable-sdl2 --enable-libsnappy --enable-libsoxr --enable-libsrt --enable-libsvtav1 --enable-libtwolame --enable-libuavs3d --disable-libdrm --enable-vaapi --enable-vapoursynth --disable-libvidstab --enable-libvvenc --disable-whisper --disable-libx264 --disable-libx265 --disable-libxavs2 --disable-libxvid --enable-libzimg --enable-libzvbi --extra-cflags=-DLIBTWOLAME_STATIC --extra-cxxflags= --extra-libs=-lgomp --extra-ldflags=-pthread --extra-ldexeflags= --cc=x86_64-w64-mingw32-gcc --cxx=x86_64-w64-mingw32-g++ --ar=x86_64-w64-mingw32-gcc-ar --ranlib=x86_64-w64-mingw32-gcc-ranlib --nm=x86_64-w64-mingw32-gcc-nm --extra-version=20261031
  ```

- **Using your own build:** you may replace the files listed above with another build of FFmpeg. YT Downloader only needs `ffmpeg.exe` and `ffprobe.exe` in `bin\`, with whatever libraries they need beside them.
- FFmpeg is a trademark of Fabrice Bellard, originator of the FFmpeg project.

## Inside `YTDownloader.exe` and `_internal\`

### Qt 6.12.0 and Qt for Python (PySide6-Essentials 6.12.0, shiboken6 6.12.0)

- **Files:** everything in `_internal\PySide6\` and `_internal\shiboken6\`
- **What it does:** draws the window.
- **Where it came from:** the `PySide6-Essentials` and `shiboken6` packages on PyPI, version 6.12.0, unmodified. The build tool copies in only the parts the app uses.
- **Licence:** Qt and Qt for Python are offered under LGPL-3.0-only, GPL-2.0-only, GPL-3.0-only or a commercial licence. YT Downloader uses them under the **GNU Lesser General Public License, version 3**. `licenses\qt\LGPL-3.0.txt` is that licence and `licenses\qt\GPL-3.0.txt` is the GPL version 3 it builds on.
- **Using your own build:** the Qt libraries are separate files that the app loads when it starts, not part of `YTDownloader.exe`. You may replace them with your own compatible builds of the same libraries.
- **Source code:**
  - Qt: <https://download.qt.io/official_releases/qt/6.12/6.12.0/single/>
  - Qt for Python: <https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.12.0-src/>
- **Components inside Qt:** Qt contains code from other projects under their own licences. Qt's documentation lists them: <https://doc.qt.io/qt-6/licenses-used-in-qt.html>. The package also carries `opengl32sw.dll`, a software OpenGL library that Qt ships for Windows.

### Python 3.13.2

- **Files:** `_internal\python313.dll`, `_internal\python3.dll`, `_internal\base_library.zip`, the `.pyd` files directly in `_internal\`, and `libcrypto-3.dll`, `libssl-3.dll` and `libffi-8.dll`
- **What it does:** runs the app's own code.
- **Where it came from:** the standard build of Python for Windows from python.org, unmodified.
- **Licence:** Python Software Foundation License Version 2, in `licenses\python\LICENSE.txt`. That file is copied from the Python installation the app was built with.
- **Components that come with Python:** the files above include bzip2, libffi, OpenSSL 3.0.15, liblzma, mpdecimal and zlib. `licenses\python\LICENSE.txt` carries the texts for bzip2 and libffi and the Apache License 2.0, which is OpenSSL's licence. The licence texts of OpenSSL, liblzma, mpdecimal and zlib are also in `licenses\yt-dlp\THIRD_PARTY_LICENSES.txt`, because yt-dlp's executable contains the same libraries.
- **Source code:** <https://www.python.org/downloads/release/python-3132/>

### PyInstaller 6.22.3

- **Files:** the start-up code inside `YTDownloader.exe`
- **What it does:** starts Python and the app from the files in `_internal\`.
- **Licence:** GPL-2.0-or-later with an exception that allows programs packaged with PyInstaller to be distributed under any terms. The text is in `licenses\pyinstaller\COPYING.txt`.
- **Source code:** <https://github.com/pyinstaller/pyinstaller/tree/v6.22.3>

### Microsoft Visual C++ runtime

- **Files:** `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `MSVCP140.dll`, `MSVCP140_1.dll` and `MSVCP140_2.dll`, in `_internal\` and in the two folders named above
- **Where it came from:** they come with Python and with the Qt for Python packages.
- **Licence:** these are Microsoft's redistributable runtime libraries, © Microsoft Corporation. The conditions for passing them on are set out under "Additional Conditions for this Windows binary build" in `licenses\python\LICENSE.txt`.
