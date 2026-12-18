# YouTube Whisperer

A modern, lightweight desktop YouTube video and audio downloader with a clean dark-theme interface, powered by **yt-dlp** and **FFmpeg**.

Designed around a fast, distraction-free workflow:

**Paste URL → Analyze → Choose Quality → Download**

---

## Features

- **Minimal Dark UI**: Clean, modern typography, high-DPI anti-aliased icons, rounded cards, and smooth progress animations without clutter or unnecessary menus.
- **Fast Video Analysis** (without downloading the video):
  - High-resolution video thumbnail preview
  - Title, channel name, duration, and formatted upload date
  - Expandable video description
  - Available resolutions (`144p` through `4K`/`8K`), containers (`MP4`, `WebM`), and video codecs (`H.264`, `VP9`, `AV1`, `H.265`)
  - HDR detection (`HDR10`, `HLG`, `Dolby Vision`, or `SDR`)
  - Audio stream bitrates and codecs (`AAC`, `Opus`)
  - Estimated file sizes before downloading (including combined video + audio stream estimates)
  - In-memory metadata caching to avoid redundant API calls
- **Smart Download Options**:
  - Prioritizes **MP4 with compatible H.264 + AAC codecs** when available
  - Video download in your chosen format, resolution, and codec
  - Audio-only download in **M4A** (native AAC when available) or **MP3** (`128`, `192`, `320 kbps` via FFmpeg)
  - Custom destination folder picker (remembered across launches)
  - Instant cancellation with automatic cleanup of `.part` temporary files
- **Real-Time Download Telemetry**:
  - Live progress bar and percentage
  - Current download speed, downloaded/total size, and remaining time (ETA)
  - One-click **Open File** and **Open Folder** buttons upon completion
  - Non-blocking background threads keep the UI responsive at all times

---

## Project Structure

```text
youtube-whisperer/
├── app.py                      # Application entry point
├── requirements.txt            # Runtime dependencies
├── requirements-dev.txt        # Testing & PyInstaller packaging dependencies
├── README.md                   # Documentation & build instructions
├── src/
│   ├── config.py               # App constants & persistent user settings
│   ├── logging_setup.py        # Rotating file + console logging
│   ├── core/
│   │   ├── analyzer.py         # Fast yt-dlp metadata & format parser
│   │   ├── cache.py            # Thread-safe LRU + TTL metadata cache
│   │   ├── dependencies.py     # Runtime yt-dlp & FFmpeg/FFprobe checks
│   │   ├── downloader.py       # yt-dlp + FFmpeg download & cancel engine
│   │   ├── models.py           # Typed dataclasses & human-readable formatters
│   │   └── url_validator.py    # YouTube URL validation & canonicalization
│   └── ui/
│       ├── icons.py            # Anti-aliased Pillow vector-style icons & thumbnails
│       ├── main_window.py      # Main desktop GUI window
│       ├── theme.py            # Dark palette, fonts, and spacing tokens
│       └── widgets.py          # Notification banner & expandable description
└── tests/                      # Unit and end-to-end verification tests
```

---

## Prerequisites

1. **Python 3.10+** (tested on Python 3.12)
2. **FFmpeg** (required for merging HD video/audio streams and converting audio to MP3/M4A):
   - **Windows (WinGet)**:
     ```powershell
     winget install Gyan.FFmpeg
     ```
   - **macOS (Homebrew)**:
     ```bash
     brew install ffmpeg
     ```
   - **Ubuntu / Debian**:
     ```bash
     sudo apt update && sudo apt install ffmpeg
     ```

The app checks for `yt-dlp` and `ffmpeg` at startup and displays a status badge in the top-right corner.

---

## Installation & Running

1. Create and activate a virtual environment:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   *(On macOS/Linux: `source .venv/bin/activate`)*

2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```

3. Launch the application:
   ```powershell
   python app.py
   ```

---

## Usage

1. Copy a YouTube video URL (`youtube.com/watch?v=...`, `youtu.be/...`, `youtube.com/shorts/...`, etc.).
2. Click **Paste** (or paste directly into the input field) and click **Analyze** (or press `Enter`).
3. Review the video details, available resolutions, codecs, HDR badge, and expandable description.
4. Choose **Video** or **Audio Only**, select your desired **Format**, **Resolution / Bitrate**, and **Codec**, and optionally pick a download folder with **Browse**.
5. Click **Download**. Watch real-time progress, speed, size, and ETA, or click **Cancel** at any time.
6. When complete, click **Open File** or **Open Folder**.

---

## Building a Standalone Executable (PyInstaller)

You can build a single self-contained executable (including Python, CustomTkinter, Pillow, `yt-dlp`, the app icon, and FFmpeg/FFprobe) using the included [build_exe.py](build_exe.py) script:

1. Install development/build dependencies:
   ```powershell
   pip install -r requirements-dev.txt
   ```

2. Run the build script:
   ```powershell
   python build_exe.py
   ```

3. The self-contained executable is generated at `dist/Youtube Whisperer.exe` (or `dist/Youtube Whisperer` on macOS/Linux) — copy or move it straight to your Desktop and double-click to run with no separate Python or FFmpeg setup required.

---

## Troubleshooting & Logs

- Rotating application logs are written to:
  - **Windows**: `%LOCALAPPDATA%\YouTubeWhisperer\logs\youtube_whisperer.log`
  - **macOS / Linux**: `~/.local/share/YouTubeWhisperer/logs/youtube_whisperer.log`
- If YouTube changes extraction behavior, update `yt-dlp`:
  ```powershell
  pip install --upgrade yt-dlp
  ```
- Respect copyright laws, creator rights, and YouTube's Terms of Service when downloading media. Only download videos you have permission or a license to download.
