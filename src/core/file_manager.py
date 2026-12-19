"""Smart File Naming, Auto Organizer, and Duplicate Detector."""

from __future__ import annotations

import hashlib
import logging
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from src.core.models import AppSettings, MediaAnalysis, MediaType

logger = logging.getLogger(__name__)

MEDIA_EXTENSIONS = {
    ".mp4", ".webm", ".mkv", ".mov", ".avi", ".m4v",
    ".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus",
    ".jpg", ".jpeg", ".png", ".webp", ".gif",
}


def sanitize_component(value: str, max_len: int = 80, fallback: str = "Unknown") -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (value or "")).strip(" ._")
    cleaned = re.sub(r"\s+", " ", cleaned)
    if not cleaned:
        return fallback
    return cleaned[:max_len].rstrip(" ._")


class SmartNamer:
    """Renders safe, collision-free filenames from user naming templates."""

    TOKENS = (
        "{title}",
        "{creator}",
        "{platform}",
        "{upload_date}",
        "{download_date}",
        "{resolution}",
        "{format}",
    )

    @staticmethod
    def build_stem(
        *,
        template: str,
        analysis: MediaAnalysis,
        resolution: str = "",
        file_format: str = "mp4",
        download_date: str | None = None,
        use_smart_naming: bool = True,
    ) -> str:
        if not use_smart_naming or not (template or "").strip():
            return sanitize_component(analysis.title, max_len=120, fallback="downloaded_media")

        dl_date = download_date or datetime.now().strftime("%Y-%m-%d")
        up_date = analysis.upload_date_raw or analysis.upload_date_display or "UnknownDate"
        if len(up_date) == 8 and up_date.isdigit():
            up_date = f"{up_date[:4]}-{up_date[4:6]}-{up_date[6:]}"

        res_clean = (resolution or analysis.media_type.value).replace(" ", "")
        replacements = {
            "{title}": sanitize_component(analysis.title, max_len=80, fallback="Media"),
            "{creator}": sanitize_component(analysis.creator, max_len=40, fallback="Creator"),
            "{platform}": sanitize_component(analysis.platform.folder_name, max_len=24, fallback="Media"),
            "{upload_date}": sanitize_component(up_date, max_len=20, fallback="UnknownDate"),
            "{download_date}": sanitize_component(dl_date, max_len=20, fallback=dl_date),
            "{resolution}": sanitize_component(res_clean, max_len=24, fallback="Best"),
            "{format}": sanitize_component(file_format.lower(), max_len=12, fallback="mp4"),
        }

        rendered = template
        for token, val in replacements.items():
            rendered = rendered.replace(token, val)

        # Collapse repeated separators like __ or --
        rendered = re.sub(r"_{2,}", "_", rendered)
        rendered = re.sub(r"\s{2,}", " ", rendered).strip(" _.-")
        return sanitize_component(rendered, max_len=140, fallback=sanitize_component(analysis.title, 120, "media"))

    @staticmethod
    def preview_filename(
        template: str,
        *,
        title: str = "Sample Video Title",
        creator: str = "Creator",
        platform: str = "YouTube",
        upload_date: str = "2026-12-01",
        resolution: str = "1080p",
        file_format: str = "mp4",
    ) -> str:
        from src.core.models import PlatformId

        sample = MediaAnalysis(
            platform=PlatformId.YOUTUBE,
            media_id="sample",
            canonical_url="https://www.youtube.com/watch?v=sample12345",
            media_type=MediaType.VIDEO,
            title=title,
            creator=creator,
            upload_date_raw=upload_date.replace("-", ""),
            upload_date_display=upload_date,
        )
        stem = SmartNamer.build_stem(
            template=template,
            analysis=sample,
            resolution=resolution,
            file_format=file_format,
            use_smart_naming=True,
        )
        # Allow previewing custom platform name if supplied
        if platform and platform != "YouTube" and "{platform}" in template:
            stem = stem.replace("YouTube", sanitize_component(platform, 24))
        return f"{stem}.{file_format.lower()}"


class AutoOrganizer:
    """Computes target subfolder inside base directory according to organization rules."""

    @staticmethod
    def resolve_target_dir(
        base_dir: Path,
        settings: AppSettings,
        analysis: MediaAnalysis,
        *,
        mode_override: str | None = None,
        use_auto_organizer: bool = True,
    ) -> Path:
        if not use_auto_organizer or not settings.auto_organize_enabled:
            return base_dir

        rule = settings.organize_mode
        effective_mode = mode_override or analysis.media_type.value

        if rule == "platform":
            sub = Path(analysis.platform.folder_name)
        elif rule == "creator":
            sub = Path(sanitize_component(analysis.creator, max_len=48, fallback="Unknown Creator"))
        elif rule == "media_type":
            mapping = {
                "video": "Videos",
                "audio": "Audio",
                "image": "Images",
                "gif": "GIFs",
                "carousel": "Carousels",
                "playlist": "Playlists",
            }
            sub = Path(mapping.get(effective_mode, "Media"))
        elif rule == "download_date":
            sub = Path(datetime.now().strftime("%Y-%m-%d"))
        elif rule == "custom":
            raw_rule = (settings.organize_custom_rule or "{platform}").strip()
            parts: list[str] = []
            for seg in re.split(r"[\\/]+", raw_rule):
                if not seg:
                    continue
                replaced = (
                    seg.replace("{platform}", analysis.platform.folder_name)
                    .replace("{creator}", sanitize_component(analysis.creator, 40, "Creator"))
                    .replace("{media_type}", effective_mode.capitalize())
                    .replace("{date}", datetime.now().strftime("%Y-%m-%d"))
                )
                parts.append(sanitize_component(replaced, max_len=48, fallback="Folder"))
            sub = Path(*parts) if parts else Path(analysis.platform.folder_name)
        else:
            return base_dir

        target = base_dir / sub
        target.mkdir(parents=True, exist_ok=True)
        return target


@dataclass(frozen=True)
class DuplicateGroup:
    """Group of 2+ matching files identified by exact hash or media content fingerprint."""

    match_kind: str  # "exact" | "media_content"
    signature: str
    file_size_bytes: int
    paths: list[Path]


def _sha256_file(path: Path, *, max_bytes: int | None = None) -> str:
    h = hashlib.sha256()
    remaining = max_bytes
    with path.open("rb") as fh:
        while True:
            to_read = 256 * 1024 if remaining is None else min(256 * 1024, remaining)
            if to_read <= 0:
                break
            chunk = fh.read(to_read)
            if not chunk:
                break
            h.update(chunk)
            if remaining is not None:
                remaining -= len(chunk)
    return h.hexdigest()


def _media_stream_fingerprint(path: Path, ffmpeg_path: str | None) -> str | None:
    """Compute a decoded media MD5 fingerprint using FFmpeg (ignores filename, container, and tags)."""
    if not ffmpeg_path:
        return None
    try:
        proc = subprocess.run(
            [
                ffmpeg_path,
                "-v",
                "error",
                "-i",
                str(path),
                "-map",
                "0:v?",
                "-map",
                "0:a?",
                "-f",
                "md5",
                "-",
            ],
            capture_output=True,
            text=True,
            timeout=25,
            check=False,
        )
        out = proc.stdout.strip()
        if proc.returncode == 0 and out.startswith("MD5="):
            return out
    except Exception as exc:  # noqa: BLE001
        logger.debug("Stream fingerprint failed for %s: %s", path, exc)
    return None


class DuplicateDetector:
    """Scans folders for exact file-hash duplicates and optional identical media-content duplicates."""

    def scan(
        self,
        folders: list[Path],
        *,
        include_media_content: bool = False,
        ffmpeg_path: str | None = None,
        recursive: bool = True,
        on_progress: Callable[[str], None] | None = None,
    ) -> list[DuplicateGroup]:
        files: list[Path] = []
        seen_paths: set[Path] = set()
        for folder in folders:
            if not folder.exists() or not folder.is_dir():
                continue
            iterator = folder.rglob("*") if recursive else folder.glob("*")
            for p in iterator:
                if p.is_file() and p.suffix.lower() in MEDIA_EXTENSIONS:
                    resolved = p.resolve()
                    if resolved not in seen_paths:
                        seen_paths.add(resolved)
                        files.append(p)

        if on_progress:
            on_progress(f"Indexed {len(files)} media files. Grouping by size...")

        # 1. Exact duplicate detection: size -> quick head hash -> full SHA-256
        by_size: dict[int, list[Path]] = {}
        for f in files:
            try:
                sz = f.stat().st_size
                if sz > 0:
                    by_size.setdefault(sz, []).append(f)
            except OSError:
                continue

        groups: list[DuplicateGroup] = []
        exact_member_paths: set[Path] = set()

        for sz, candidates in by_size.items():
            if len(candidates) < 2:
                continue
            by_head: dict[str, list[Path]] = {}
            for p in candidates:
                try:
                    by_head.setdefault(_sha256_file(p, max_bytes=64 * 1024), []).append(p)
                except OSError:
                    continue
            for head_group in by_head.values():
                if len(head_group) < 2:
                    continue
                by_full: dict[str, list[Path]] = {}
                for p in head_group:
                    try:
                        by_full.setdefault(_sha256_file(p), []).append(p)
                    except OSError:
                        continue
                for full_hash, matches in by_full.items():
                    if len(matches) >= 2:
                        sorted_matches = sorted(matches, key=lambda x: str(x).lower())
                        groups.append(
                            DuplicateGroup(
                                match_kind="exact",
                                signature=full_hash[:16],
                                file_size_bytes=sz,
                                paths=sorted_matches,
                            )
                        )
                        for m in sorted_matches:
                            exact_member_paths.add(m.resolve())

        # 2. Optional identical media content detection across different containers/tags
        if include_media_content and ffmpeg_path:
            if on_progress:
                on_progress("Checking decoded media fingerprints for remuxed duplicates...")
            # Include one representative from each exact group so remuxed variants still match it
            skip_redundant: set[Path] = set()
            for g in groups:
                for extra_p in g.paths[1:]:
                    skip_redundant.add(extra_p.resolve())

            by_stream_fp: dict[str, list[Path]] = {}
            for f in files:
                if f.resolve() in skip_redundant:
                    continue
                fp = _media_stream_fingerprint(f, ffmpeg_path)
                if fp:
                    by_stream_fp.setdefault(fp, []).append(f)

            for fp, matches in by_stream_fp.items():
                if len(matches) >= 2:
                    sorted_matches = sorted(matches, key=lambda x: str(x).lower())
                    first_size = sorted_matches[0].stat().st_size if sorted_matches[0].exists() else 0
                    groups.append(
                        DuplicateGroup(
                            match_kind="media_content",
                            signature=hashlib.md5(fp.encode("utf-8")).hexdigest()[:16],
                            file_size_bytes=first_size,
                            paths=sorted_matches,
                        )
                    )

        return groups
