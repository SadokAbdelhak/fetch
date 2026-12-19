# Whisperer — Multi-Platform Media Downloader

A lightweight, minimalist desktop media downloader for **YouTube**, **TikTok**, **Instagram**, **X (Twitter)**, **Facebook**, and **Reddit**, built with **PySide6**, **yt-dlp**, **FFmpeg**, and **SQLite**.

**Simple interface. Powerful functionality. Does exactly what it needs to do.**

---

## Supported Platforms

| Platform | Supported Media & Options |
| :--- | :--- |
| **YouTube** | Video resolutions (`144p`–`4K`/`8K`), MP4 & WebM, codec selection (`H.264`, `VP9`, `AV1`), HDR detection, audio-only (`M4A`, `MP3`) |
| **TikTok** | Clean watermark-free streams when legitimately provided by the source, watermarked fallback when applicable, audio/sound download, creator metadata |
| **Instagram** | Reels, videos, images, and multi-item carousels with per-item selection |
| **X (Twitter)** | Videos (all available resolutions) and animated GIFs (MP4 or FFmpeg-converted `.gif`), author metadata |
| **Facebook** | Public videos and Reels, available quality options, audio extraction |
| **Reddit** | `v.redd.it` videos (with automatic FFmpeg audio+video merging), images, GIFs, galleries, subreddit & author metadata |

> **Permissions & Content Policy:** Only publicly accessible media and content you have permission or a license to download are supported. The app never bypasses login walls, private accounts, or DRM.

---

## Interface & Themes

- **Home Screen**: Clean 6-platform selector with official vector icons and quick access to **History** and **Settings**.
- **Dedicated Platform Screens**: Tailored URL validation, Paste & Analyze, adaptive metadata display, expandable descriptions, and format/quality selection.
- **5 Complete Themes** (instant switching, persisted in SQLite):
  - **Claude-inspired** — Warm off-white background with muted terracotta accents
  - **Classy** — Warm grays and understated bronze
  - **Minimal** — Crisp white canvas with thin hairline borders
  - **Dark** — Deep charcoal with subtle contrast
  - **Midnight** — Near-black navy with cool accents
- **Settings**: Theme picker with live color swatches, default download folder, default video quality & file format, auto-open folder toggle, FFmpeg status, and `yt-dlp` update checker.
- **Download History**: Lightweight SQLite-backed history showing thumbnails, filenames, platform badges, sizes, and formats, with **Open**, **Folder**, and **Remove** actions (removing entries never deletes files on disk).

---

## Project Structure

```text
youtube-whisperer/
├── app.py                              # Application entry point
├── build_exe.py                        # Standalone PyInstaller executable builder
├── requirements.txt                    # Runtime dependencies (yt-dlp, PySide6-Essentials, pillow)
├── requirements-dev.txt                # Testing & packaging dependencies (pytest, pyinstaller)
├── README.md                           # Setup, FFmpeg, and packaging documentation
├── src/
│   ├── config.py                       # App constants & standard paths
│   ├── logging_setup.py                # Rotating file + console logging
│   ├── core/
│   │   ├── adapters/                   # Platform-specific extraction adapters
│   │   │   ├── base.py                 # Shared stream normalization & yt-dlp helpers
│   │   │   ├── youtube.py
│   │   │   ├── tiktok.py
│   │   │   ├── instagram.py
│   │   │   ├── twitter.py
│   │   │   ├── facebook.py
│   │   │   └── reddit.py
│   │   ├── analyzer.py                 # Platform router + metadata cache integration
│   │   ├── cache.py                    # Thread-safe LRU + TTL metadata cache
│   │   ├── database.py                 # SQLite preferences & download history
│   │   ├── dependencies.py             # FFmpeg/FFprobe & yt-dlp checks + update checker
│   │   ├── downloader.py               # Unified yt-dlp, FFmpeg, image, & carousel downloader
│   │   ├── models.py                   # Typed domain models & formatters
│   │   └── platform_detector.py        # Per-platform URL validation & canonicalization
│   └── ui/
│       ├── file_actions.py             # Cross-platform Open File / Open Folder helpers
│       ├── icons.py                    # Anti-aliased QPainter icons for all 6 platforms & UI
│       ├── main_window.py              # Stacked main window & theme coordinator
│       ├── themes.py                   # 5 theme palettes & QSS generator
│       ├── workers.py                  # QThread async workers & thumbnail byte cache
│       ├── pages/                      # Home, Platform, Settings, and History screens
│       └── widgets/                    # Banner, expandable description, carousel selector
└── tests/                              # Unit, adapter, database, and PySide6 UI tests
```

---

## Prerequisites & FFmpeg Setup

1. **Python 3.10+** (tested on Python 3.12)
2. **FFmpeg** (required for merging adaptive video/audio streams and converting audio/GIFs; bundled automatically in `Youtube Whisperer.exe`):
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

---

## Installation & Running from Source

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

## Building a Standalone Executable

To compile a single portable Windows executable (`dist/Youtube Whisperer.exe`) that bundles Python, PySide6, `yt-dlp`, the app icon, and `ffmpeg.exe` / `ffprobe.exe`:

1. Install build dependencies:
   ```powershell
   pip install -r requirements-dev.txt
   ```

2. Run the builder:
   ```powershell
   python build_exe.py
   ```

3. Copy `dist/Youtube Whisperer.exe` to your Desktop and double-click to run.

---

## Running Tests

```powershell
pytest -v
```
