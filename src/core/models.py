"""Typed domain models and formatting helpers for video analysis and downloads."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal


def format_bytes(num_bytes: int | float | None, *, approximate: bool = False) -> str:
    """Format byte counts into human-readable units (e.g., '42.6 MB')."""
    if num_bytes is None or num_bytes <= 0:
        return "Unknown size"
    prefix = "~" if approximate else ""
    value = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{prefix}{int(value)} B"
            return f"{prefix}{value:.1f} {unit}"
        value /= 1024.0
    return f"{prefix}{value:.1f} TB"


def format_duration(seconds: int | float | None) -> str:
    """Format duration seconds as HH:MM:SS or MM:SS."""
    if seconds is None or seconds < 0:
        return "--:--"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_eta(seconds: int | float | None) -> str:
    """Format remaining download time cleanly."""
    if seconds is None or seconds < 0:
        return "--:--"
    return format_duration(seconds)


def format_speed(bytes_per_sec: float | None) -> str:
    """Format download throughput (e.g., '4.8 MB/s')."""
    if bytes_per_sec is None or bytes_per_sec <= 0:
        return "-- MB/s"
    return f"{format_bytes(bytes_per_sec)}/s"


@dataclass(frozen=True)
class DependencyStatus:
    """Result of runtime environment dependency inspection."""

    yt_dlp_available: bool
    yt_dlp_version: str | None
    ffmpeg_available: bool
    ffmpeg_path: str | None
    ffprobe_available: bool
    ffprobe_path: str | None

    @property
    def all_ready(self) -> bool:
        return self.yt_dlp_available and self.ffmpeg_available

    def summary_message(self) -> str:
        issues: list[str] = []
        if not self.yt_dlp_available:
            issues.append("yt-dlp is not installed")
        if not self.ffmpeg_available:
            issues.append("FFmpeg was not found on PATH (needed for HD video merging and MP3/M4A conversion)")
        return "; ".join(issues) if issues else "All dependencies ready"


@dataclass(frozen=True)
class VideoFormatOption:
    """Selectable video stream option (paired with compatible audio if video-only)."""

    format_id: str
    audio_format_id: str | None
    container: str  # e.g., "mp4", "webm"
    height: int
    width: int | None
    fps: int | None
    resolution_label: str  # e.g., "1080p", "4K (2160p)"
    video_codec: str  # normalized label e.g., "H.264", "VP9", "AV1"
    raw_vcodec: str
    audio_codec: str | None
    dynamic_range: str  # e.g., "SDR", "HDR10", "HLG", "Dolby Vision"
    is_hdr: bool
    estimated_bytes: int | None
    is_size_estimated: bool
    has_muxed_audio: bool
    needs_ffmpeg_merge: bool
    compatibility_rank: int  # Lower is more compatible (e.g., MP4 + H.264 = 0)
    tbr_kbps: float | None = None

    @property
    def selector_string(self) -> str:
        """Build the exact yt-dlp format selector string."""
        if self.audio_format_id and not self.has_muxed_audio:
            return f"{self.format_id}+{self.audio_format_id}"
        return self.format_id

    @property
    def quality_badge(self) -> str:
        fps_part = f" {self.fps}fps" if self.fps and self.fps > 30 else ""
        hdr_part = f" {self.dynamic_range}" if self.is_hdr else ""
        return f"{self.resolution_label}{fps_part}{hdr_part}"

    @property
    def codec_label(self) -> str:
        if self.audio_codec:
            return f"{self.video_codec} + {self.audio_codec}"
        return self.video_codec

    @property
    def size_label(self) -> str:
        return format_bytes(self.estimated_bytes, approximate=self.is_size_estimated)


@dataclass(frozen=True)
class AudioFormatOption:
    """Selectable audio-only download option."""

    target_container: Literal["m4a", "mp3"]
    source_format_id: str
    source_codec: str  # e.g., "AAC", "Opus"
    source_ext: str
    bitrate_kbps: int
    estimated_bytes: int | None
    is_size_estimated: bool
    requires_transcode: bool
    display_label: str

    @property
    def size_label(self) -> str:
        return format_bytes(self.estimated_bytes, approximate=self.is_size_estimated)


@dataclass
class VideoMetadata:
    """Analyzed metadata and available download options for a YouTube video."""

    video_id: str
    canonical_url: str
    title: str
    channel: str
    duration_seconds: int | None
    upload_date_display: str
    description: str
    thumbnail_url: str | None
    has_hdr: bool
    hdr_labels: list[str] = field(default_factory=list)
    available_resolutions: list[str] = field(default_factory=list)
    available_containers: list[str] = field(default_factory=list)
    available_codecs: list[str] = field(default_factory=list)
    source_audio_streams: list[str] = field(default_factory=list)
    video_options: list[VideoFormatOption] = field(default_factory=list)
    audio_options: list[AudioFormatOption] = field(default_factory=list)
    is_live: bool = False

    @property
    def duration_display(self) -> str:
        if self.is_live:
            return "LIVE"
        return format_duration(self.duration_seconds)


@dataclass(frozen=True)
class DownloadRequest:
    """User-configured download job."""

    metadata: VideoMetadata
    mode: Literal["video", "audio"]
    output_dir: Path
    video_option: VideoFormatOption | None = None
    audio_option: AudioFormatOption | None = None


@dataclass(frozen=True)
class DownloadProgress:
    """Real-time progress snapshot emitted by the downloader."""

    stage: Literal["preparing", "downloading", "merging", "converting", "finished", "cancelled", "error"]
    percent: float  # 0.0 to 100.0
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    speed_bytes_per_sec: float | None = None
    eta_seconds: int | None = None
    status_text: str = ""
    stream_label: str = ""


@dataclass(frozen=True)
class DownloadResult:
    """Outcome of a completed or stopped download job."""

    success: bool
    cancelled: bool = False
    output_file: Path | None = None
    output_dir: Path | None = None
    error_message: str | None = None
