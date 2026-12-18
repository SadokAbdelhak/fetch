"""Unit tests for analyzer format parsing, HDR detection, and codec prioritization."""

from src.core.analyzer import parse_info_dict


def test_parse_info_dict_prioritizes_mp4_h264_and_detects_hdr() -> None:
    raw_info = {
        "id": "test1234567",
        "title": "Sample 4K HDR Video",
        "channel": "Blender Foundation",
        "duration": 120,
        "upload_date": "20250115",
        "description": "Creative Commons test clip",
        "thumbnails": [
            {"url": "https://img.example.com/low.jpg", "width": 320, "height": 180},
            {"url": "https://img.example.com/high.jpg", "width": 1280, "height": 720},
        ],
        "formats": [
            {
                "format_id": "140",
                "ext": "m4a",
                "vcodec": "none",
                "acodec": "mp4a.40.2",
                "abr": 128,
                "filesize": 1_920_000,
            },
            {
                "format_id": "251",
                "ext": "webm",
                "vcodec": "none",
                "acodec": "opus",
                "abr": 160,
                "filesize": 2_400_000,
            },
            {
                "format_id": "18",
                "ext": "mp4",
                "width": 640,
                "height": 360,
                "fps": 30,
                "vcodec": "avc1.42001E",
                "acodec": "mp4a.40.2",
                "filesize": 8_000_000,
            },
            {
                "format_id": "137",
                "ext": "mp4",
                "width": 1920,
                "height": 1080,
                "fps": 30,
                "vcodec": "avc1.640028",
                "acodec": "none",
                "filesize": 25_000_000,
                "dynamic_range": "SDR",
            },
            {
                "format_id": "399",
                "ext": "mp4",
                "width": 1920,
                "height": 1080,
                "fps": 30,
                "vcodec": "av01.0.08M.08",
                "acodec": "none",
                "filesize": 15_000_000,
                "dynamic_range": "SDR",
            },
            {
                "format_id": "337",
                "ext": "webm",
                "width": 3840,
                "height": 2160,
                "fps": 60,
                "vcodec": "vp9.2",
                "acodec": "none",
                "tbr": 18000,
                "dynamic_range": "HDR10",
            },
        ],
    }

    meta = parse_info_dict(raw_info, "https://www.youtube.com/watch?v=test1234567")

    assert meta.title == "Sample 4K HDR Video"
    assert meta.channel == "Blender Foundation"
    assert meta.upload_date_display == "Jan 15, 2025"
    assert meta.duration_display == "2:00"
    assert meta.thumbnail_url == "https://img.example.com/high.jpg"
    assert meta.has_hdr is True
    assert "HDR10" in meta.hdr_labels
    assert meta.available_resolutions == ["4K (2160p)", "1080p", "360p"]

    # At 1080p MP4, H.264 must be ranked ahead of AV1
    mp4_1080 = [o for o in meta.video_options if o.container == "mp4" and o.height == 1080]
    assert len(mp4_1080) == 2
    assert mp4_1080[0].video_codec == "H.264"
    assert mp4_1080[0].estimated_bytes == 25_000_000 + 1_920_000
    assert mp4_1080[0].selector_string == "137+140"

    # WebM 4K HDR size estimated from tbr + paired opus audio
    webm_4k = [o for o in meta.video_options if o.container == "webm" and o.height == 2160]
    assert len(webm_4k) == 1
    assert webm_4k[0].is_hdr is True
    assert webm_4k[0].is_size_estimated is True
    assert webm_4k[0].estimated_bytes is not None

    # Audio options contain native M4A + FFmpeg MP3 tiers
    assert any(a.target_container == "m4a" and not a.requires_transcode for a in meta.audio_options)
    assert any(a.target_container == "mp3" and a.bitrate_kbps == 320 for a in meta.audio_options)
