"""Build a self-contained standalone executable ('dist/Youtube Whisperer.exe').

Bundles Python, CustomTkinter, Pillow, yt-dlp, SSL certificates, app icon,
and FFmpeg/FFprobe binaries into a single portable Windows executable.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

from src.core.dependencies import check_dependencies

ROOT = Path(__file__).resolve().parent
ASSETS_DIR = ROOT / "assets"
ICON_PATH = ASSETS_DIR / "youtube_whisperer.ico"
EXE_NAME = "Youtube Whisperer"


def generate_app_icon(icon_path: Path = ICON_PATH) -> Path:
    """Create a crisp multi-resolution Windows .ico file for YouTube Whisperer."""
    icon_path.parent.mkdir(parents=True, exist_ok=True)
    size = 512
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded indigo card background
    margin = 24
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=110,
        fill="#6366F1",
    )
    # Subtle highlight border
    draw.rounded_rectangle(
        [margin, margin, size - margin, size - margin],
        radius=110,
        outline="#818CF8",
        width=8,
    )
    # Crisp white play triangle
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
        "--add-binary",
        f"{deps.ffmpeg_path}{sep}.",
        "--collect-all",
        "customtkinter",
        "--collect-submodules",
        "yt_dlp",
        "--collect-data",
        "certifi",
    ]

    if deps.ffprobe_path:
        cmd.extend(["--add-binary", f"{deps.ffprobe_path}{sep}."])

    cmd.append(str(ROOT / "app.py"))

    print("Running PyInstaller...")
    result = subprocess.run(cmd, cwd=ROOT)
    if result.returncode != 0:
        return result.returncode

    dist_exe = ROOT / "dist" / (f"{EXE_NAME}.exe" if os.name == "nt" else EXE_NAME)
    if dist_exe.exists():
        size_mb = dist_exe.stat().st_size / (1024 * 1024)
        print(f"Build succeeded: {dist_exe} ({size_mb:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
