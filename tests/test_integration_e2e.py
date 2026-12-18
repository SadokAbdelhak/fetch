"""End-to-end integration tests using legally downloadable Creative Commons YouTube media."""

from __future__ import annotations

import subprocess
import threading
from pathlib import Path

from src.core.analyzer import VideoAnalyzer
from src.core.cache import MetadataCache
from src.core.dependencies import check_dependencies
from src.core.downloader import VideoDownloader
from src.core.models import DownloadProgress, DownloadRequest
from src.ui.widgets import fetch_thumbnail_bytes

# Blender Foundation's Creative Commons "Big Buck Bunny" trailer (~33s, small & fast)
CC_TEST_URL = "https://www.youtube.com/watch?v=YE7VzlLtp-4"


def test_full_e2e_analyze_download_and_cancel(tmp_path: Path) -> None:
    deps = check_dependencies()
    assert deps.all_ready, deps.summary_message()

    cache = MetadataCache()
    analyzer = VideoAnalyzer(cache=cache)

    # 1. Real metadata analysis
    meta = analyzer.analyze(CC_TEST_URL)
    assert meta.video_id == "YE7VzlLtp-4"
    assert meta.title
    assert meta.channel
    assert meta.duration_seconds and meta.duration_seconds > 0
    assert len(meta.video_options) > 0
    assert len(meta.audio_options) > 0

    # Verify cache hit works cleanly
    cached_meta = analyzer.analyze(CC_TEST_URL)
    assert cached_meta is meta

    # Verify thumbnail download works
    if meta.thumbnail_url:
        thumb_bytes = fetch_thumbnail_bytes(meta.thumbnail_url)
        assert thumb_bytes is not None and len(thumb_bytes) > 1024

    downloader = VideoDownloader()

    # 2. Download an MP4 video option (preferring a DASH merged stream if available, smallest height for test speed)
    mp4_merge_opts = [
        o for o in meta.video_options if o.container == "mp4" and o.needs_ffmpeg_merge
    ]
    mp4_opts = mp4_merge_opts or [o for o in meta.video_options if o.container == "mp4"]
    assert mp4_opts, "Expected at least one MP4 option"
    chosen_video = sorted(mp4_opts, key=lambda o: o.height)[0]

    video_progress_events: list[DownloadProgress] = []
    cancel_ev = threading.Event()
    v_req = DownloadRequest(
        metadata=meta,
        mode="video",
        output_dir=tmp_path,
        video_option=chosen_video,
    )
    v_res = downloader.download(v_req, video_progress_events.append, cancel_ev)
    assert v_res.success is True, v_res.error_message
    assert v_res.output_file is not None and v_res.output_file.exists()
    assert v_res.output_file.stat().st_size > 10_000
    assert any(p.stage == "downloading" for p in video_progress_events)
    assert video_progress_events[-1].stage == "finished"

    # Verify with ffprobe that the merged MP4 is valid media with video stream
    if deps.ffprobe_path:
        probe = subprocess.run(
            [
                deps.ffprobe_path,
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(v_res.output_file),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        assert "video" in probe.stdout

    # 3. Download Audio-Only MP3 via FFmpeg
    mp3_opts = [a for a in meta.audio_options if a.target_container == "mp3"]
    assert mp3_opts, "Expected MP3 audio options"
    chosen_audio = sorted(mp3_opts, key=lambda a: a.bitrate_kbps)[0]  # 128 kbps for fast test

    audio_progress_events: list[DownloadProgress] = []
    a_req = DownloadRequest(
        metadata=meta,
        mode="audio",
        output_dir=tmp_path,
        audio_option=chosen_audio,
    )
    a_res = downloader.download(a_req, audio_progress_events.append, threading.Event())
    assert a_res.success is True, a_res.error_message
    assert a_res.output_file is not None and a_res.output_file.exists()
    assert a_res.output_file.suffix.lower() == ".mp3"
    assert a_res.output_file.stat().st_size > 5_000

    # 4. Test real cancellation during download
    cancel_dir = tmp_path / "cancel_test"
    cancel_dir.mkdir()
    cancel_flag = threading.Event()

    def cancel_on_first_chunk(prog: DownloadProgress) -> None:
        if prog.stage == "downloading":
            cancel_flag.set()

    largest_video = sorted(mp4_opts, key=lambda o: -o.height)[0]
    c_req = DownloadRequest(
        metadata=meta,
        mode="video",
        output_dir=cancel_dir,
        video_option=largest_video,
    )
    c_res = downloader.download(c_req, cancel_on_first_chunk, cancel_flag)
    assert c_res.cancelled is True
    assert c_res.success is False
