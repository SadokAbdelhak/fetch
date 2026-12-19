"""Typed domain models across platforms, formats, settings, and download history."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Literal


class PlatformId(str, Enum):
    YOUTUBE = "youtube"
    TIKTOK = "tiktok"
    INSTAGRAM = "instagram"
    TWITTER = "twitter"
    FACEBOOK = "facebook"
    REDDIT = "reddit"

    @property
    def display_name(self) -> str:
        return {
            PlatformId.YOUTUBE: "YouTube",
            PlatformId.TIKTOK: "TikTok",
            PlatformId.INSTAGRAM: "Instagram",
            PlatformId.TWITTER: "X (Twitter)",
            PlatformId.FACEBOOK: "Facebook",
            PlatformId.REDDIT: "Reddit",
        }[self]


class MediaType(str, Enum):
    VIDEO = "video"
    AUDIO = "audio"
    IMAGE = "image"
    GIF = "gif"
    CAROUSEL = "carousel"


def format_bytes(num_bytes: int | float | None, *, approximate: bool = False) -> str:
    """Format byte counts into readable units (e.g. '42.6 MB')."""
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
    """Format seconds as HH:MM:SS or MM:SS."""
    if seconds is None or seconds < 0:
        return "--:--"
    total = int(round(seconds))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def format_eta(seconds: int | float | None) -> str:
    if seconds is None or seconds < 0:
        return "--:--"
    return format_duration(seconds)


def format_speed(bytes_per_sec: float | None) -> str:
    if bytes_per_sec is None or bytes_per_sec <= 0:
        return "-- MB/s"
    return f"{format_bytes(bytes_per_sec)}/s"


@dataclass(frozen=True)
class DependencyStatus:
    """Runtime status of yt-dlp, FFmpeg, and FFprobe."""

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
            issues.append("FFmpeg was not found (needed for stream merging and audio/GIF conversion)")
        return "; ".join(issues) if issues else "All dependencies ready"


@dataclass(frozen=True)
class VideoFormatOption:
    """Selectable video stream option (paired with compatible audio when separate)."""

    format_id: str
    audio_format_id: str | None
    container: str  # "mp4", "webm", "gif"
    height: int
    width: int | None
    fps: int | None
    resolution_label: str
    video_codec: str
    raw_vcodec: str
    audio_codec: str | None
    dynamic_range: str
    is_hdr: bool
    estimated_bytes: int | None
    is_size_estimated: bool
    has_muxed_audio: bool
    needs_ffmpeg_merge: bool
    compatibility_rank: int
    tbr_kbps: float | None = None
    is_watermarked: bool = False
    variant_note: str = ""  # e.g., "Watermark-Free", "With Watermark", "HD", "SD", "GIF"
    convert_to_gif: bool = False

    @property
    def selector_string(self) -> str:
        if self.audio_format_id and not self.has_muxed_audio and not self.convert_to_gif:
            return f"{self.format_id}+{self.audio_format_id}"
        return self.format_id

    @property
    def size_label(self) -> str:
        return format_bytes(self.estimated_bytes, approximate=self.is_size_estimated)


@dataclass(frozen=True)
class AudioFormatOption:
    """Selectable audio-only download option."""

    target_container: Literal["m4a", "mp3"]
    source_format_id: str
    source_codec: str
    source_ext: str
    bitrate_kbps: int
    estimated_bytes: int | None
    is_size_estimated: bool
    requires_transcode: bool
    display_label: str

    @property
    def size_label(self) -> str:
        return format_bytes(self.estimated_bytes, approximate=self.is_size_estimated)


@dataclass(frozen=True)
class ImageOption:
    """Direct downloadable image or animated GIF asset."""

    url: str
    ext: str  # "jpg", "png", "webp", "gif"
    width: int | None = None
    height: int | None = None
    estimated_bytes: int | None = None
    label: str = "Original Image"

    @property
    def resolution_label(self) -> str:
        if self.width and self.height:
            return f"{self.width}×{self.height}"
        return self.ext.upper()

    @property
    def size_label(self) -> str:
        return format_bytes(self.estimated_bytes, approximate=False)


@dataclass
class CarouselItem:
    """Single slide within a multi-item post (e.g. Instagram carousel or Reddit gallery)."""

    index: int
    item_id: str
    media_type: MediaType
    title: str
    source_url: str
    thumbnail_url: str | None = None
    duration_seconds: int | None = None
    video_options: list[VideoFormatOption] = field(default_factory=list)
    image_options: list[ImageOption] = field(default_factory=list)
    selected: bool = True

    @property
    def summary_label(self) -> str:
        if self.media_type == MediaType.IMAGE:
            res = self.image_options[0].resolution_label if self.image_options else "Image"
            return f"Item {self.index} · Image ({res})"
        if self.media_type == MediaType.GIF:
            return f"Item {self.index} · GIF"
        dur = f" ({format_duration(self.duration_seconds)})" if self.duration_seconds else ""
        res = self.video_options[0].resolution_label if self.video_options else "Video"
        return f"Item {self.index} · Video {res}{dur}"


@dataclass
class MediaAnalysis:
    """Unified platform-adapted media analysis returned by any platform adapter."""

    platform: PlatformId
    media_id: str
    canonical_url: str
    media_type: MediaType
    title: str
    creator: str
    creator_handle: str | None = None
    duration_seconds: int | None = None
    upload_date_display: str = "Unknown date"
    description: str = ""
    thumbnail_url: str | None = None
    has_hdr: bool = False
    hdr_labels: list[str] = field(default_factory=list)
    available_resolutions: list[str] = field(default_factory=list)
    available_containers: list[str] = field(default_factory=list)
    available_codecs: list[str] = field(default_factory=list)
    source_audio_streams: list[str] = field(default_factory=list)
    video_options: list[VideoFormatOption] = field(default_factory=list)
    audio_options: list[AudioFormatOption] = field(default_factory=list)
    image_options: list[ImageOption] = field(default_factory=list)
    carousel_items: list[CarouselItem] = field(default_factory=list)
    extra_metadata: dict[str, str] = field(default_factory=dict)
    is_live: bool = False
    has_watermark_free_option: bool = False

    @property
    def duration_display(self) -> str:
        if self.is_live:
            return "LIVE"
        if self.duration_seconds is None:
            return "N/A"
        return format_duration(self.duration_seconds)


@dataclass(frozen=True)
class DownloadRequest:
    """User-configured download job."""

    analysis: MediaAnalysis
    mode: Literal["video", "audio", "image", "carousel"]
    output_dir: Path
    video_option: VideoFormatOption | None = None
    audio_option: AudioFormatOption | None = None
    image_option: ImageOption | None = None
    carousel_items: list[CarouselItem] = field(default_factory=list)


@dataclass(frozen=True)
class DownloadProgress:
    """Real-time progress snapshot emitted during a download."""

    stage: Literal["preparing", "downloading", "merging", "converting", "finished", "cancelled", "error"]
    percent: float
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    speed_bytes_per_sec: float | None = None
    eta_seconds: int | None = None
    status_text: str = ""


@dataclass(frozen=True)
class DownloadResult:
    """Outcome of a completed, cancelled, or failed download."""

    success: bool
    cancelled: bool = False
    output_file: Path | None = None
    output_files: list[Path] = field(default_factory=list)
    output_dir: Path | None = None
    format_label: str = ""
    file_size_bytes: int | None = None
    error_message: str | None = None


@dataclass
class AppSettings:
    """User preferences persisted in SQLite."""

    theme: str = "claude"
    download_dir: str = ""
    default_video_quality: str = "1080p"  # "best", "2160p", "1440p", "1080p", "720p", "480p"
    default_file_format: str = "mp4"  # "mp4", "webm", "m4a", "mp3"
    auto_open_folder: bool = False

    def resolved_download_dir(self, fallback: Path) -> Path:
        if self.download_dir:
            candidate = Path(self.download_dir)
            if candidate.exists() and candidate.is_dir():
                return candidate
        return fallback


@dataclass(frozen=True)
class HistoryEntry:
    """Download history entry persisted in SQLite."""

    id: int
    platform: PlatformId
    title: str
    file_name: str
    file_path: str
    thumbnail_url: str | None
    file_size_bytes: int | None
    format_label: str
    downloaded_at: str
