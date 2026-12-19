"""End-to-end tests for FFprobe Inspector, Format Converter, Video Trimmer, and Video Compressor."""

import subprocess
import threading
from pathlib import Path

from src.core.dependencies import check_dependencies
from src.core.media_tools import (
    compress_video_file,
    convert_media_file,
    extract_video_frame,
    inspect_media_file,
    supported_output_formats,
    trim_video_file,
)


def _create_sample_mp4(path: Path) -> None:
    deps = check_dependencies()
    assert deps.ffmpeg_available and deps.ffmpeg_path
    subprocess.run(
        [
            deps.ffmpeg_path,
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=24:duration=3",
            "-f",
            "lavfi",
            "-i",
            "sine=frequency=520:duration=3",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        capture_output=True,
        check=True,
    )


def test_inspector_converter_trimmer_compressor_pipeline(tmp_path: Path) -> None:
    src_mp4 = tmp_path / "sample.mp4"
    _create_sample_mp4(src_mp4)

    # 1. Media Inspector (FFprobe)
    insp = inspect_media_file(src_mp4)
    assert insp.has_video is True
    assert insp.has_audio is True
    assert insp.width == 320 and insp.height == 240
    assert insp.aspect_ratio == "4:3"
    assert insp.duration_seconds and insp.duration_seconds >= 2.5
    assert "File Name: sample.mp4" in insp.to_clipboard_text()
    assert {"mp4", "mkv", "mov", "webm", "avi", "mp3", "m4a", "wav", "flac", "aac", "ogg"}.issubset(
        set(supported_output_formats(insp))
    )

    # 2. Format Converter (MP4 -> MP3, WAV, MKV)
    out_dir = tmp_path / "converted"
    mp3_path = convert_media_file(
        src_mp4, out_dir, "mp3", on_progress=lambda _p, _m: None, cancel_event=threading.Event()
    )
    assert mp3_path.exists() and mp3_path.suffix == ".mp3"
    mp3_insp = inspect_media_file(mp3_path)
    assert mp3_insp.has_audio is True and mp3_insp.has_video is False
    # Audio-only file should NOT offer video output containers
    assert "mp4" not in supported_output_formats(mp3_insp)
    assert "wav" in supported_output_formats(mp3_insp)

    mkv_path = convert_media_file(
        src_mp4, out_dir, "mkv", on_progress=lambda _p, _m: None, cancel_event=threading.Event()
    )
    assert mkv_path.exists() and mkv_path.suffix == ".mkv"

    # 3. Video Trimmer + Frame Extraction
    frame_jpg = extract_video_frame(src_mp4, 1.0)
    assert frame_jpg is not None and len(frame_jpg) > 500

    trimmed = trim_video_file(
        src_mp4,
        tmp_path / "trimmed",
        start_sec=0.5,
        end_sec=2.0,
        target_format="mp4",
        quality_mode="high",
        on_progress=lambda _p, _m: None,
        cancel_event=threading.Event(),
    )
    assert trimmed.exists()
    trimmed_insp = inspect_media_file(trimmed)
    assert trimmed_insp.duration_seconds and 1.0 <= trimmed_insp.duration_seconds <= 2.2

    # 4. Video Compressor + Before/After comparison
    comp_path, before, after = compress_video_file(
        src_mp4,
        tmp_path / "compressed",
        preset_id="strong",
        max_height=240,
        on_progress=lambda _p, _m: None,
        cancel_event=threading.Event(),
    )
    assert comp_path.exists()
    assert before.file_size_bytes == src_mp4.stat().st_size
    assert after.file_size_bytes == comp_path.stat().st_size
