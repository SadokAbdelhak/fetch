"""FFmpeg & FFprobe media tools: Inspector, Format Converter, Video Trimmer, and Video Compressor."""

from __future__ import annotations

import json
import logging
import math
import subprocess
import threading
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from src.core.dependencies import check_dependencies
from src.core.downloader import build_unique_base_path
from src.core.models import format_bytes, format_duration

logger = logging.getLogger(__name__)

VIDEO_CONTAINERS = ("mp4", "webm", "mkv", "mov", "avi")
AUDIO_CONTAINERS = ("mp3", "m4a", "wav", "flac", "aac", "ogg")
VIDEO_INPUT_EXTS = {".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v", ".flv", ".wmv", ".ts"}
AUDIO_INPUT_EXTS = {".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus", ".wma"}


@dataclass(frozen=True)
class MediaInspection:
    file_path: Path
    file_name: str
    file_size_bytes: int
    container_format: str
    duration_seconds: float | None
    bitrate_bps: int | None
    has_video: bool
    video_codec: str
    width: int | None
    height: int | None
    fps: float | None
    aspect_ratio: str
    has_audio: bool
    audio_codec: str
    audio_channels: int | None
    audio_sample_rate: int | None
    metadata_tags: dict[str, str] = field(default_factory=dict)
    created_at: str = "Unknown"
    modified_at: str = "Unknown"

    @property
    def resolution_display(self) -> str:
        if self.width and self.height:
            return f"{self.width} × {self.height}"
        return "N/A"

    @property
    def fps_display(self) -> str:
        if self.fps and self.fps > 0:
            val = f"{self.fps:.2f}".rstrip("0").rstrip(".")
            return f"{val} fps"
        return "N/A"

    @property
    def bitrate_display(self) -> str:
        if self.bitrate_bps and self.bitrate_bps > 0:
            return f"{int(round(self.bitrate_bps / 1000))} kbps"
        return "N/A"

    @property
    def audio_channels_display(self) -> str:
        if not self.audio_channels:
            return "N/A"
        if self.audio_channels == 1:
            return "1 (Mono)"
        if self.audio_channels == 2:
            return "2 (Stereo)"
        return f"{self.audio_channels} channels"

    @property
    def sample_rate_display(self) -> str:
        if self.audio_sample_rate and self.audio_sample_rate > 0:
            return f"{self.audio_sample_rate:,} Hz"
        return "N/A"

    def to_clipboard_text(self) -> str:
        lines = [
            f"File Name: {self.file_name}",
            f"File Size: {format_bytes(self.file_size_bytes)} ({self.file_size_bytes:,} bytes)",
            f"Container: {self.container_format}",
            f"Duration: {format_duration(self.duration_seconds)}",
            f"Overall Bitrate: {self.bitrate_display}",
            f"Created: {self.created_at}",
            f"Modified: {self.modified_at}",
            "",
            "[Video]",
            f"Codec: {self.video_codec}",
            f"Resolution: {self.resolution_display}",
            f"Frame Rate: {f'{self.fps:.2f} fps' if self.fps else 'N/A'}",
            f"Aspect Ratio: {self.aspect_ratio}",
            "",
            "[Audio]",
            f"Codec: {self.audio_codec}",
            f"Channels: {self.audio_channels_display}",
            f"Sample Rate: {self.sample_rate_display}",
        ]
        if self.metadata_tags:
            lines.append("")
            lines.append("[Metadata]")
            for k, v in self.metadata_tags.items():
                lines.append(f"{k}: {v}")
        return "\n".join(lines)


def _parse_fps(rate_str: str | None) -> float | None:
    if not rate_str or rate_str in ("0/0", "N/A"):
        return None
    if "/" in rate_str:
        num, den = rate_str.split("/", 1)
        try:
            n, d = float(num), float(den)
            return n / d if d > 0 else None
        except ValueError:
            return None
    try:
        return float(rate_str)
    except ValueError:
        return None


def _compute_aspect_ratio(width: int | None, height: int | None, dar: str | None) -> str:
    if dar and dar not in ("0:1", "N/A"):
        return dar
    if width and height and width > 0 and height > 0:
        g = math.gcd(width, height)
        return f"{width // g}:{height // g}"
    return "N/A"


def inspect_media_file(path: Path) -> MediaInspection:
    """Extract comprehensive media metadata using FFprobe and filesystem stats."""
    if not path.exists() or not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")

    deps = check_dependencies()
    if not deps.ffprobe_available or not deps.ffprobe_path:
        raise RuntimeError("FFprobe is required for Media Inspector and was not found.")

    stat = path.stat()
    created_ts = getattr(stat, "st_birthtime", None) or stat.st_ctime
    created_str = datetime.fromtimestamp(created_ts).strftime("%Y-%m-%d %H:%M:%S")
    modified_str = datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")

    proc = subprocess.run(
        [
            deps.ffprobe_path,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=20,
        check=False,
    )
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError("FFprobe could not read this file. It may not be a valid media file.")

    data = json.loads(proc.stdout)
    fmt = data.get("format") or {}
    streams = data.get("streams") or []

    video_stream = next((s for s in streams if s.get("codec_type") == "video" and s.get("disposition", {}).get("attached_pic") != 1), None)
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    duration = None
    if fmt.get("duration"):
        try:
            duration = float(fmt["duration"])
        except ValueError:
            pass

    bitrate = None
    if fmt.get("bit_rate"):
        try:
            bitrate = int(float(fmt["bit_rate"]))
        except ValueError:
            pass

    v_codec = str(video_stream.get("codec_long_name") or video_stream.get("codec_name") or "None") if video_stream else "None"
    width = int(video_stream["width"]) if video_stream and video_stream.get("width") else None
    height = int(video_stream["height"]) if video_stream and video_stream.get("height") else None
    fps = _parse_fps(video_stream.get("avg_frame_rate") or video_stream.get("r_frame_rate")) if video_stream else None
    aspect = _compute_aspect_ratio(width, height, video_stream.get("display_aspect_ratio") if video_stream else None)

    a_codec = str(audio_stream.get("codec_long_name") or audio_stream.get("codec_name") or "None") if audio_stream else "None"
    a_channels = int(audio_stream["channels"]) if audio_stream and audio_stream.get("channels") else None
    a_rate = int(audio_stream["sample_rate"]) if audio_stream and audio_stream.get("sample_rate") else None

    tags: dict[str, str] = {}
    for k, v in (fmt.get("tags") or {}).items():
        if v is not None and str(v).strip():
            tags[str(k)] = str(v).strip()

    container = str(fmt.get("format_long_name") or fmt.get("format_name") or path.suffix.lstrip(".").upper())

    return MediaInspection(
        file_path=path,
        file_name=path.name,
        file_size_bytes=stat.st_size,
        container_format=container,
        duration_seconds=duration,
        bitrate_bps=bitrate,
        has_video=video_stream is not None,
        video_codec=v_codec,
        width=width,
        height=height,
        fps=fps,
        aspect_ratio=aspect,
        has_audio=audio_stream is not None,
        audio_codec=a_codec,
        audio_channels=a_channels,
        audio_sample_rate=a_rate,
        metadata_tags=tags,
        created_at=created_str,
        modified_at=modified_str,
    )


def supported_output_formats(inspection: MediaInspection) -> list[str]:
    """Return technically valid target formats for a given inspected media file."""
    formats: list[str] = []
    if inspection.has_video:
        formats.extend(VIDEO_CONTAINERS)
    if inspection.has_audio or inspection.has_video:
        formats.extend(AUDIO_CONTAINERS)
    return formats


def _run_ffmpeg_with_progress(
    cmd: list[str],
    total_duration_sec: float | None,
    on_progress: Callable[[float, str], None],
    cancel_event: threading.Event,
) -> tuple[int, str]:
    """Execute an FFmpeg command reading `-progress pipe:1` for smooth real-time progress."""
    proc = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
    )

    stderr_lines: list[str] = []

    def drain_stderr() -> None:
        assert proc.stderr is not None
        for line in proc.stderr:
            stderr_lines.append(line)

    err_thread = threading.Thread(target=drain_stderr, daemon=True)
    err_thread.start()

    assert proc.stdout is not None
    try:
        for line in proc.stdout:
            if cancel_event.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                return -999, "Cancelled by user."
            line = line.strip()
            if line.startswith("out_time_us=") and total_duration_sec and total_duration_sec > 0:
                try:
                    us = int(line.split("=", 1)[1])
                    pct = min(99.0, max(0.0, (us / 1_000_000.0) / total_duration_sec * 100.0))
                    on_progress(pct, f"Processing ({pct:.0f}%)...")
                except ValueError:
                    pass
            elif line == "progress=end":
                on_progress(100.0, "Finalizing...")
    finally:
        proc.wait()
        err_thread.join(timeout=2)

    return proc.returncode, "".join(stderr_lines)


def convert_media_file(
    input_path: Path,
    output_dir: Path,
    target_format: str,
    *,
    preserve_quality: bool = True,
    on_progress: Callable[[float, str], None],
    cancel_event: threading.Event,
) -> Path:
    """Convert a local audio or video file to target_format using FFmpeg."""
    deps = check_dependencies()
    if not deps.ffmpeg_available or not deps.ffmpeg_path:
        raise RuntimeError("FFmpeg is required for Format Converter.")

    inspection = inspect_media_file(input_path)
    fmt = target_format.lower().strip(".")
    valid = supported_output_formats(inspection)
    if fmt not in valid:
        raise ValueError(f"Cannot convert {input_path.name} to .{fmt} (no compatible stream).")

    output_dir.mkdir(parents=True, exist_ok=True)
    dest_path = build_unique_base_path(output_dir, input_path.stem, fmt).with_suffix(f".{fmt}")

    cmd: list[str] = [
        deps.ffmpeg_path,
        "-y",
        "-i",
        str(input_path),
        "-progress",
        "pipe:1",
        "-nostats",
    ]

    if fmt in AUDIO_CONTAINERS:
        cmd.append("-vn")
        if fmt == "mp3":
            cmd.extend(["-c:a", "libmp3lame", "-q:a", "2" if preserve_quality else "4"])
        elif fmt == "m4a":
            cmd.extend(["-c:a", "aac", "-b:a", "256k" if preserve_quality else "160k"])
        elif fmt == "aac":
            cmd.extend(["-c:a", "aac", "-b:a", "256k", "-f", "adts"])
        elif fmt == "wav":
            cmd.extend(["-c:a", "pcm_s16le"])
        elif fmt == "flac":
            cmd.extend(["-c:a", "flac"])
        elif fmt == "ogg":
            cmd.extend(["-c:a", "libvorbis", "-q:a", "6" if preserve_quality else "4"])
    else:
        src_v = inspection.video_codec.lower()
        src_a = inspection.audio_codec.lower()
        if fmt == "mp4":
            v_args = ["-c:v", "copy"] if ("h.264" in src_v or "avc" in src_v) else ["-c:v", "libx264", "-crf", "18" if preserve_quality else "23", "-preset", "medium"]
            a_args = ["-c:a", "copy"] if ("aac" in src_a or "mp3" in src_a) else ["-c:a", "aac", "-b:a", "192k"]
            cmd.extend([*v_args, *a_args, "-movflags", "+faststart"])
        elif fmt == "mov":
            v_args = ["-c:v", "copy"] if ("h.264" in src_v or "avc" in src_v) else ["-c:v", "libx264", "-crf", "18", "-preset", "medium"]
            a_args = ["-c:a", "copy"] if ("aac" in src_a or "pcm" in src_a) else ["-c:a", "aac", "-b:a", "192k"]
            cmd.extend([*v_args, *a_args])
        elif fmt == "mkv":
            cmd.extend(["-c", "copy"])
        elif fmt == "webm":
            v_args = ["-c:v", "copy"] if ("vp9" in src_v or "vp8" in src_v or "av1" in src_v) else ["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-row-mt", "1"]
            a_args = ["-c:a", "copy"] if ("opus" in src_a or "vorbis" in src_a) else ["-c:a", "libopus", "-b:a", "160k"]
            cmd.extend([*v_args, *a_args])
        elif fmt == "avi":
            cmd.extend(["-c:v", "mpeg4", "-q:v", "4", "-c:a", "libmp3lame", "-b:a", "192k"])

    cmd.append(str(dest_path))
    on_progress(0.0, f"Converting {input_path.name}...")
    rc, stderr = _run_ffmpeg_with_progress(cmd, inspection.duration_seconds, on_progress, cancel_event)
    if rc == -999:
        dest_path.unlink(missing_ok=True)
        raise InterruptedError("Conversion cancelled.")
    if rc != 0 or not dest_path.exists():
        dest_path.unlink(missing_ok=True)
        raise RuntimeError(stderr.splitlines()[-1] if stderr.strip() else "FFmpeg conversion failed.")
    on_progress(100.0, "Conversion complete")
    return dest_path


def extract_video_frame(input_path: Path, timestamp_sec: float, max_width: int = 640) -> bytes | None:
    """Extract a single JPEG preview frame at timestamp_sec using FFmpeg."""
    deps = check_dependencies()
    if not deps.ffmpeg_available or not deps.ffmpeg_path:
        return None
    ts = max(0.0, timestamp_sec)
    try:
        proc = subprocess.run(
            [
                deps.ffmpeg_path,
                "-ss",
                f"{ts:.3f}",
                "-i",
                str(input_path),
                "-frames:v",
                "1",
                "-vf",
                f"scale='min({max_width},iw)':-2",
                "-f",
                "image2",
                "-vcodec",
                "mjpeg",
                "-q:v",
                "4",
                "pipe:1",
            ],
            capture_output=True,
            timeout=10,
            check=False,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        if proc.returncode == 0 and proc.stdout:
            return proc.stdout
    except Exception as exc:  # noqa: BLE001
        logger.debug("Frame extraction failed: %s", exc)
    return None


def trim_video_file(
    input_path: Path,
    output_dir: Path,
    start_sec: float,
    end_sec: float,
    *,
    target_format: str = "same",
    quality_mode: str = "copy",  # "copy" | "high" | "medium"
    on_progress: Callable[[float, str], None],
    cancel_event: threading.Event,
) -> Path:
    """Trim a local video file between start_sec and end_sec using FFmpeg."""
    deps = check_dependencies()
    if not deps.ffmpeg_available or not deps.ffmpeg_path:
        raise RuntimeError("FFmpeg is required for Video Trimmer.")
    if end_sec <= start_sec:
        raise ValueError("End timestamp must be greater than start timestamp.")

    src_ext = input_path.suffix.lstrip(".").lower() or "mp4"
    out_ext = src_ext if target_format == "same" else target_format.lower()
    output_dir.mkdir(parents=True, exist_ok=True)
    dest_path = build_unique_base_path(output_dir, f"{input_path.stem}_trimmed", out_ext).with_suffix(f".{out_ext}")

    clip_duration = max(0.1, end_sec - start_sec)
    use_copy = quality_mode == "copy" and (out_ext == src_ext or out_ext == "mkv")

    cmd: list[str] = [
        deps.ffmpeg_path,
        "-y",
        "-ss",
        f"{start_sec:.3f}",
        "-to",
        f"{end_sec:.3f}",
        "-i",
        str(input_path),
        "-progress",
        "pipe:1",
        "-nostats",
    ]

    if use_copy:
        cmd.extend(["-c", "copy", "-avoid_negative_ts", "make_zero"])
    else:
        crf = "18" if quality_mode == "high" else "23"
        if out_ext == "webm":
            cmd.extend(["-c:v", "libvpx-vp9", "-crf", "28" if quality_mode == "high" else "33", "-b:v", "0", "-c:a", "libopus"])
        else:
            cmd.extend(["-c:v", "libx264", "-crf", crf, "-preset", "medium", "-c:a", "aac", "-b:a", "192k"])

    cmd.append(str(dest_path))
    on_progress(0.0, "Trimming clip...")
    rc, stderr = _run_ffmpeg_with_progress(cmd, clip_duration, on_progress, cancel_event)
    if rc == -999:
        dest_path.unlink(missing_ok=True)
        raise InterruptedError("Trimming cancelled.")
    if rc != 0 or not dest_path.exists():
        dest_path.unlink(missing_ok=True)
        raise RuntimeError(stderr.splitlines()[-1] if stderr.strip() else "FFmpeg trimming failed.")
    on_progress(100.0, "Trimming complete")
    return dest_path


@dataclass(frozen=True)
class CompressionPreset:
    id: str
    label: str
    crf: int
    audio_kbps: int
    description: str


COMPRESSION_PRESETS: dict[str, CompressionPreset] = {
    "light": CompressionPreset("light", "Light compression", 21, 160, "Near-original visual quality (CRF 21)"),
    "balanced": CompressionPreset("balanced", "Balanced", 25, 128, "Good balance of clarity and smaller size (CRF 25)"),
    "strong": CompressionPreset("strong", "Strong compression", 30, 96, "Smallest file size with noticeable compression (CRF 30)"),
    "custom": CompressionPreset("custom", "Custom", 24, 128, "Use custom resolution and target video bitrate"),
}


def estimate_compressed_bytes(
    duration_seconds: float | None,
    target_video_kbps: int | None,
    audio_kbps: int = 128,
) -> int | None:
    """Rough estimate when target bitrate is explicitly specified (never promised as exact)."""
    if not duration_seconds or duration_seconds <= 0 or not target_video_kbps or target_video_kbps <= 0:
        return None
    total_kbps = target_video_kbps + audio_kbps
    return int((total_kbps * 1000.0 / 8.0) * duration_seconds)


def compress_video_file(
    input_path: Path,
    output_dir: Path,
    *,
    preset_id: str = "balanced",
    max_height: int | None = None,
    custom_video_kbps: int | None = None,
    on_progress: Callable[[float, str], None],
    cancel_event: threading.Event,
) -> tuple[Path, MediaInspection, MediaInspection]:
    """Compress a video file with FFmpeg and return (output_path, before_info, after_info)."""
    deps = check_dependencies()
    if not deps.ffmpeg_available or not deps.ffmpeg_path:
        raise RuntimeError("FFmpeg is required for Video Compressor.")

    before = inspect_media_file(input_path)
    preset = COMPRESSION_PRESETS.get(preset_id, COMPRESSION_PRESETS["balanced"])
    output_dir.mkdir(parents=True, exist_ok=True)
    dest_path = build_unique_base_path(output_dir, f"{input_path.stem}_compressed", "mp4").with_suffix(".mp4")

    cmd: list[str] = [
        deps.ffmpeg_path,
        "-y",
        "-i",
        str(input_path),
        "-progress",
        "pipe:1",
        "-nostats",
    ]

    if max_height and before.height and before.height > max_height:
        cmd.extend(["-vf", f"scale=-2:{max_height}"])

    if preset_id == "custom" and custom_video_kbps and custom_video_kbps > 0:
        cmd.extend([
            "-c:v", "libx264",
            "-b:v", f"{custom_video_kbps}k",
            "-maxrate", f"{int(custom_video_kbps * 1.4)}k",
            "-bufsize", f"{custom_video_kbps * 2}k",
            "-preset", "medium",
        ])
    else:
        cmd.extend(["-c:v", "libx264", "-crf", str(preset.crf), "-preset", "medium"])

    cmd.extend(["-c:a", "aac", "-b:a", f"{preset.audio_kbps}k", "-movflags", "+faststart", str(dest_path)])

    on_progress(0.0, f"Compressing {input_path.name}...")
    rc, stderr = _run_ffmpeg_with_progress(cmd, before.duration_seconds, on_progress, cancel_event)
    if rc == -999:
        dest_path.unlink(missing_ok=True)
        raise InterruptedError("Compression cancelled.")
    if rc != 0 or not dest_path.exists():
        dest_path.unlink(missing_ok=True)
        raise RuntimeError(stderr.splitlines()[-1] if stderr.strip() else "FFmpeg compression failed.")

    after = inspect_media_file(dest_path)
    on_progress(100.0, "Compression complete")
    return dest_path, before, after
