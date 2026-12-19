"""Unit tests for Smart File Naming, Auto Organizer, and Duplicate Detector."""

import subprocess
from pathlib import Path

from src.core.dependencies import check_dependencies
from src.core.file_manager import AutoOrganizer, DuplicateDetector, SmartNamer
from src.core.models import AppSettings, MediaAnalysis, MediaType, PlatformId


def _sample_analysis(platform: PlatformId = PlatformId.YOUTUBE) -> MediaAnalysis:
    return MediaAnalysis(
        platform=platform,
        media_id="abc12345678",
        canonical_url="https://www.youtube.com/watch?v=abc12345678",
        media_type=MediaType.VIDEO,
        title="Invalid: Title* With/Chars?",
        creator="Blender Foundation",
        upload_date_raw="20260514",
        upload_date_display="May 14, 2026",
    )


def test_smart_namer_template_and_sanitization() -> None:
    analysis = _sample_analysis()
    stem = SmartNamer.build_stem(
        template="{platform}_{creator}_{title}_{resolution}",
        analysis=analysis,
        resolution="1080p",
        file_format="mp4",
        use_smart_naming=True,
    )
    assert stem == "YouTube_Blender Foundation_Invalid_ Title_ With_Chars_1080p"
    for bad in '<>:"/\\|?*':
        assert bad not in stem

    preview = SmartNamer.preview_filename("{platform}_{creator}_{title}_{resolution}", resolution="720p", file_format="webm")
    assert preview.endswith("_720p.webm")


def test_auto_organizer_rules(tmp_path: Path) -> None:
    analysis = _sample_analysis(PlatformId.TWITTER)
    settings = AppSettings(auto_organize_enabled=True, organize_mode="platform")
    assert AutoOrganizer.resolve_target_dir(tmp_path, settings, analysis) == tmp_path / "X"

    settings.organize_mode = "creator"
    assert AutoOrganizer.resolve_target_dir(tmp_path, settings, analysis) == tmp_path / "Blender Foundation"

    settings.organize_mode = "media_type"
    assert AutoOrganizer.resolve_target_dir(tmp_path, settings, analysis, mode_override="audio") == tmp_path / "Audio"

    settings.organize_mode = "custom"
    settings.organize_custom_rule = "{platform}/{creator}"
    assert AutoOrganizer.resolve_target_dir(tmp_path, settings, analysis) == tmp_path / "X" / "Blender Foundation"


def test_duplicate_detector_exact_and_media_content(tmp_path: Path) -> None:
    deps = check_dependencies()
    assert deps.ffmpeg_available and deps.ffmpeg_path

    # Generate a tiny real MP4 via FFmpeg
    orig = tmp_path / "original.mp4"
    subprocess.run(
        [
            deps.ffmpeg_path, "-y",
            "-f", "lavfi", "-i", "testsrc2=size=160x120:rate=15:duration=1",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
            "-c:v", "libx264", "-c:a", "aac",
            str(orig),
        ],
        capture_output=True,
        check=True,
    )

    # 1. Exact duplicate copy
    exact_copy = tmp_path / "subfolder" / "copy_of_original.mp4"
    exact_copy.parent.mkdir()
    exact_copy.write_bytes(orig.read_bytes())

    # 2. Remuxed MKV with identical media streams but different container/tags
    remuxed = tmp_path / "remuxed_same_content.mkv"
    subprocess.run(
        [deps.ffmpeg_path, "-y", "-i", str(orig), "-c", "copy", "-metadata", "title=DifferentTag", str(remuxed)],
        capture_output=True,
        check=True,
    )

    detector = DuplicateDetector()
    groups = detector.scan([tmp_path], include_media_content=True, ffmpeg_path=deps.ffmpeg_path)
    kinds = {g.match_kind for g in groups}
    assert "exact" in kinds
    assert "media_content" in kinds
    # Verify files are never deleted automatically
    assert orig.exists() and exact_copy.exists() and remuxed.exists()
