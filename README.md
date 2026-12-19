# FETCH — Multi-Platform Media Downloader & Toolkit

A lightweight, minimalist, portable desktop media downloader and local media toolkit built with **PySide6**, **yt-dlp**, **FFmpeg / FFprobe**, and **SQLite**.

**Simple interface. Powerful functionality. Does exactly what it needs to do.**

---

## Supported Platforms

| Platform | Supported Media & Capabilities |
| :--- | :--- |
| **YouTube** | Videos (`144p`–`4K`/`8K`), Shorts, Playlists (selective queueing), HDR detection, MP4/WebM/M4A/MP3 |
| **TikTok** | Watermark-free streams when legitimately provided by the source, watermarked fallback when applicable, audio/sound downloads |
| **Instagram** | Reels, videos, images, and multi-item carousels with per-item selection |
| **X (Twitter)** | Videos (available resolutions) and animated GIFs (MP4 or FFmpeg-converted `.gif`) |
| **Facebook** | Public videos and Reels, available qualities, and audio extraction |
| **Reddit** | Videos (automatic FFmpeg audio+video merging), images, GIFs, galleries, subreddit & author metadata |

> **Permissions & Content Policy:** Only publicly accessible media and content you are authorized to download are supported. FETCH never bypasses login walls, private-account restrictions, or DRM.

---

## Features

- **Minimalist Sidebar Navigation**: Organized cleanly into `HOME`, `DOWNLOADS`, `MEDIA TOOLS`, and `SETTINGS`.
- **5 Complete Themes** (instant switching, persisted locally):
  - **Claude-inspired** · **Classy** · **Minimal** · **Dark** · **Midnight**
- **Download Management**:
  - **Download Queue**: Concurrent downloads (configurable 1–6), pause/resume, cancel, reorder, retry failed/all failed, and real-time speed/ETA telemetry.
  - **Batch Downloads**: Multi-line URL paste/drop, automatic platform detection, duplicate & invalid URL detection, shared settings, bulk queueing.
  - **Network Bandwidth Limit**: Global speed cap (`KB/s` or `MB/s`) applied across active downloads.
  - **YouTube Playlists**: Select individual videos or all videos, see durations/thumbnails/estimates, and queue them cleanly.
- **Media Tools** (`FFmpeg` & `FFprobe`):
  - **Format Converter**: Batch local conversion for Video (`MP4`, `WebM`, `MKV`, `MOV`, `AVI`) and Audio (`MP3`, `M4A`, `WAV`, `FLAC`, `AAC`, `OGG`).
  - **Media Inspector**: Detailed FFprobe inspection (codecs, resolution, FPS, bitrate, aspect ratio, audio channels/sample rate, tags, dates) with one-click **Copy All Info**.
  - **Thumbnail Downloader**: Retrieve real available resolutions in single or batch mode and save in original format, JPG, PNG, or WebP.
  - **Video Trimmer**: Frame preview, timeline scrubbing, start/end selection, clip preview, and lossless stream-copy or re-encoded export.
  - **Video Compressor**: Light, Balanced, Strong, and Custom presets with resolution/bitrate controls, preview, and before/after comparison.
- **Smart File Management**:
  - **Duplicate Detector**: Exact SHA-256 hash matching plus optional decoded media fingerprint matching (never deletes files without explicit confirmation).
  - **Smart File Naming**: Custom templates (`{title}`, `{creator}`, `{platform}`, `{upload_date}`, `{download_date}`, `{resolution}`, `{format}`) with sanitization, collision prevention, and original-name restore.
  - **Auto Organizer**: Automatically sort downloads into folders by Platform, Creator, Media Type, Download Date, or Custom Rule.
  - **Custom Download Folders**: Default directory + separate custom folder per platform.
- **Link & Notification Features**:
  - **Optional Clipboard Detection**: Subtle prompt offering to analyze copied links (never auto-downloads).
  - **FETCH Sync (Cross-Device Link Sharing)**: Pair PC and Android devices via QR code or 6-character pairing code with explicit approval, exchange end-to-end encrypted (`P-256 ECDH + HKDF-SHA256 + AES-256-GCM`) URLs over local LAN or the [`sync-backend/`](sync-backend/) Cloud Relay, queue offline transfers, track delivery receipts, and review/analyze incoming links without auto-downloading.
  - **Link History & Broken Link Checker**: Searchable analyzed URL log (`data/links.db`) separate from Download History (`data/history.db`), plus polite availability checking.
  - **Desktop Notifications & Notification Center**: Deduplicated toast notifications on download/batch/conversion/compression completion.
  - **Drag & Drop**: Drop single/multiple URLs on Home/Batch or drop local media files into Converter, Inspector, Trimmer, and Compressor.

---

## Portable Mode (Default)

FETCH runs in **Portable Mode** by default with all configuration, databases, cache, and logs stored beside the executable:

```text
FETCH/
├── FETCH.exe
├── downloads/
├── data/
│   ├── settings.json
│   ├── history.db
│   ├── links.db
│   ├── cache/
│   └── logs/
├── tools/
│   ├── ffmpeg/
│   └── ffprobe/
└── README.txt
```

Move the entire `FETCH/` folder to another PC or USB drive and all settings, themes, and histories move with it. No Windows registry entries or AppData dependencies are required.

---

## Project Structure

```text
youtube-whisperer/
├── app.py
├── build_exe.py
├── requirements.txt
├── requirements-dev.txt
├── README.md
├── src/
│   ├── config.py
│   ├── logging_setup.py
│   ├── core/
│   │   ├── adapters/           # youtube, tiktok, instagram, twitter, facebook, reddit
│   │   ├── analyzer.py
│   │   ├── cache.py
│   │   ├── database.py         # HistoryDatabase (history.db) & LinkHistoryDatabase (links.db)
│   │   ├── dependencies.py
│   │   ├── downloader.py
│   │   ├── file_manager.py     # SmartNamer, AutoOrganizer, DuplicateDetector
│   │   ├── link_checker.py     # BrokenLinkChecker
│   │   ├── media_tools.py      # FFprobe Inspector, Converter, Trimmer, Compressor
│   │   ├── models.py
│   │   ├── platform_detector.py
│   │   ├── queue_manager.py
│   │   ├── settings_store.py   # Portable data/settings.json
│   │   ├── sync_crypto.py      # P-256 ECDH + AES-256-GCM encryption & QR generation
│   │   ├── sync_manager.py     # Hybrid LAN + Cloud Relay WebSocket/REST coordinator
│   │   └── sync_store.py       # Portable data/sync.db (peers, inbox, outbox, history)
│   └── ui/
│       ├── clipboard_watcher.py
│       ├── file_actions.py
│       ├── icons.py
│       ├── main_window.py
│       ├── notifications.py
│       ├── sidebar.py
│       ├── themes.py
│       ├── workers.py
│       ├── pages/              # Home, Platform, Queue, Batch, History, Links, Sync, Settings, Notifications, Tools
│       └── widgets/            # Banner, DropZone, DescriptionBox, CarouselGrid, PlaylistPanel
├── sync-backend/               # Standalone Node.js + SQLite + WebSocket Cloud Relay server
└── tests/
```

---

## Prerequisites & FFmpeg Setup

1. **Python 3.10+** (tested on Python 3.12)
2. **FFmpeg & FFprobe** (included automatically in `dist/FETCH/tools/` when building the portable package):
   - **Windows**: `winget install Gyan.FFmpeg`
   - **macOS**: `brew install ffmpeg`
   - **Ubuntu / Debian**: `sudo apt update && sudo apt install ffmpeg`

---

## Running from Source & Testing

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

Run tests:
```powershell
pip install -r requirements-dev.txt
pytest -v
```

---

## Building the Portable Windows Executable

1. Install development/build dependencies:
   ```powershell
   pip install -r requirements-dev.txt
   ```

2. Build the portable `dist/FETCH/` package:
   ```powershell
   python build_exe.py
   ```

3. Copy the generated `dist\FETCH\` folder anywhere (e.g. your Desktop) and double-click `FETCH.exe`.

---

## FETCH Sync Cloud Relay Hosting

See [`sync-backend/README.md`](sync-backend/README.md) for zero-cost / low-cost hosting instructions (Render, Fly.io, or Docker) and local development testing (`node server.mjs`). Both desktop and Android apps let you override the relay URL in the **FETCH Sync** screen if self-hosting (`FETCH_SYNC_RELAY_URL` on desktop).
