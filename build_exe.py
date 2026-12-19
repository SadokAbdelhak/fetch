"""Build portable FETCH Windows distribution (`dist/FETCH/FETCH.exe`).

Creates the self-contained Portable Mode folder structure:
  dist/FETCH/
    FETCH.exe
    downloads/
    data/
      cache/
      logs/
    tools/
      ffmpeg/ffmpeg.exe
      ffprobe/ffprobe.exe
    README.txt
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from src.core.dependencies import check_dependencies

ROOT = Path(__file__).resolve().parent
ASSETS_DIR = ROOT / "assets"
ICON_PATH = ASSETS_DIR / "youtube_whisperer.ico"
EXE_NAME = "FETCH"


def generate_app_icon(icon_path: Path = ICON_PATH) -> Path:
    icon_path.parent.mkdir(parents=True, exist_ok=True)
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    margin = 24
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=110,
        fill="#C96442",
    )
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=110,
        outline="#D97D5E",
        width=8,
    )
    tri = [
        (size * 0.39, size * 0.29),
        (size * 0.39, size * 0.71),
        (size * 0.73, size * 0.50),
    ]
    draw.polygon(tri, fill="#FFFFFF")

    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    img.save(icon_path, format="ICO", sizes=sizes)
    return icon_path


def build() -> int:
    icon = generate_app_icon()
    print(f"Generated icon: {icon}")

    deps = check_dependencies()
    if not deps.ffmpeg_available or not deps.ffmpeg_path:
        print("ERROR: FFmpeg was not found on this machine. Install FFmpeg before building.", file=sys.stderr)
        return 1

    sep = ";" if os.name == "nt" else ":"
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        EXE_NAME,
        "--icon",
        str(icon),
        "--add-data",
        f"{icon}{sep}assets",
        "--collect-submodules",
        "yt_dlp",
        "--collect-submodules",
        "cryptography",
        "--collect-submodules",
        "websocket",
    ]
    cmd.append(str(ROOT / "app.py"))

    print("Running PyInstaller...")
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        return result.returncode

    raw_exe = ROOT / "dist" / (f"{EXE_NAME}.exe" if os.name == "nt" else EXE_NAME)
    if not raw_exe.exists():
        print("ERROR: Built executable missing.", file=sys.stderr)
        return 1

    # Assemble clean Portable Mode folder: dist/FETCH/
    portable_dir = ROOT / "dist" / "FETCH"
    portable_dir.mkdir(parents=True, exist_ok=True)
    target_exe = portable_dir / raw_exe.name
    shutil.move(str(raw_exe), str(target_exe))

    (portable_dir / "downloads").mkdir(exist_ok=True)
    (portable_dir / "data" / "cache").mkdir(parents=True, exist_ok=True)
    (portable_dir / "data" / "logs").mkdir(parents=True, exist_ok=True)

    ffmpeg_dir = portable_dir / "tools" / "ffmpeg"
    ffprobe_dir = portable_dir / "tools" / "ffprobe"
    ffmpeg_dir.mkdir(parents=True, exist_ok=True)
    ffprobe_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(deps.ffmpeg_path, ffmpeg_dir / Path(deps.ffmpeg_path).name)
    if deps.ffprobe_path:
        shutil.copy2(deps.ffprobe_path, ffprobe_dir / Path(deps.ffprobe_path).name)

    (portable_dir / "README.txt").write_text(
        "FETCH Portable Media Downloader\n"
        "===============================\n\n"
        "1. Double-click FETCH.exe to launch.\n"
        "2. All settings, databases (history.db, links.db), cache, and logs are stored in 'data/'.\n"
        "3. Downloads are saved in 'downloads/' by default.\n"
        "4. FFmpeg and FFprobe are included in 'tools/'.\n"
        "5. Move this entire FETCH folder to any Windows PC or USB drive with all data preserved.\n",
        encoding="utf-8",
    )

    size_mb = target_exe.stat().st_size / (1024 * 1024)
    print(f"Portable build succeeded: {target_exe} ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
