"""Unit tests for all 6 platform adapters' parsing logic."""

from src.core.adapters.facebook import parse_facebook_info
from src.core.adapters.instagram import parse_instagram_info
from src.core.adapters.reddit import parse_reddit_info
from src.core.adapters.tiktok import parse_tiktok_info
from src.core.adapters.twitter import parse_twitter_info
from src.core.adapters.youtube import parse_youtube_info
from src.core.models import MediaType, PlatformId


def test_youtube_adapter_hdr_and_codec_priority() -> None:
    info = {
        "id": "yt123456789",
        "title": "Test YouTube HDR",
        "channel": "Blender",
        "duration": 60,
        "upload_date": "20250115",
        "formats": [
            {"format_id": "140", "ext": "m4a", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128, "filesize": 960_000},
            {"format_id": "137", "ext": "mp4", "height": 1080, "fps": 30, "vcodec": "avc1.640028", "acodec": "none", "filesize": 15_000_000},
            {"format_id": "399", "ext": "mp4", "height": 1080, "fps": 30, "vcodec": "av01.0.08M.08", "acodec": "none", "filesize": 10_000_000},
            {"format_id": "337", "ext": "webm", "height": 2160, "fps": 60, "vcodec": "vp9.2", "acodec": "none", "tbr": 18000, "dynamic_range": "HDR10"},
        ],
    }
    res = parse_youtube_info(info, "https://www.youtube.com/watch?v=yt123456789")
    assert res.platform == PlatformId.YOUTUBE
    assert res.has_hdr is True
    mp4_1080 = [o for o in res.video_options if o.container == "mp4" and o.height == 1080]
    assert mp4_1080[0].video_codec == "H.264"


def test_tiktok_adapter_watermark_free_prioritization() -> None:
    info = {
        "id": "7123456789",
        "title": "Dance Clip",
        "creator": "Creator Name",
        "uploader_id": "creatorhandle",
        "duration": 15,
        "track": "Original Sound",
        "formats": [
            {"format_id": "download_addr", "ext": "mp4", "height": 1080, "vcodec": "h264", "acodec": "aac", "format_note": "Download video, watermarked", "filesize": 4_000_000},
            {"format_id": "play_addr_h264", "ext": "mp4", "height": 1080, "vcodec": "h264", "acodec": "aac", "format_note": "Direct video", "filesize": 3_800_000},
        ],
    }
    res = parse_tiktok_info(info, "https://www.tiktok.com/@creatorhandle/video/7123456789")
    assert res.has_watermark_free_option is True
    assert res.video_options[0].is_watermarked is False
    assert res.video_options[0].variant_note == "Watermark-Free"
    assert res.video_options[1].is_watermarked is True
    assert res.video_options[1].variant_note == "With Watermark"
    assert any(a.target_container == "mp3" for a in res.audio_options)


def test_instagram_carousel_and_reel() -> None:
    carousel_info = {
        "id": "ig_post_1",
        "title": "Trip Photos",
        "uploader": "Traveler",
        "entries": [
            {"id": "s1", "ext": "jpg", "url": "https://cdn.example.com/1.jpg", "width": 1080, "height": 1350},
            {
                "id": "s2",
                "ext": "mp4",
                "duration": 12,
                "formats": [{"format_id": "v1", "ext": "mp4", "height": 1080, "vcodec": "avc1", "acodec": "mp4a", "filesize": 2_500_000}],
            },
        ],
    }
    res = parse_instagram_info(carousel_info, "https://www.instagram.com/p/ig_post_1/")
    assert res.media_type == MediaType.CAROUSEL
    assert len(res.carousel_items) == 2
    assert res.carousel_items[0].media_type == MediaType.IMAGE
    assert res.carousel_items[1].media_type == MediaType.VIDEO


def test_twitter_gif_offers_mp4_and_gif() -> None:
    info = {
        "id": "tw_1",
        "title": "Reaction GIF",
        "uploader": "Alice",
        "uploader_id": "alice",
        "duration": 4,
        "formats": [
            {"format_id": "http-832", "ext": "mp4", "height": 480, "vcodec": "avc1", "acodec": "none", "url": "https://video.twimg.com/tweet_video/abc.mp4", "filesize": 320_000},
        ],
    }
    res = parse_twitter_info(info, "https://x.com/alice/status/123")
    assert res.media_type == MediaType.GIF
    containers = {v.container for v in res.video_options}
    assert {"mp4", "gif"}.issubset(containers)
    assert any(v.convert_to_gif for v in res.video_options)


def test_facebook_reel_parsing() -> None:
    info = {
        "id": "fb_1",
        "title": "Quick Recipe",
        "uploader": "Chef Page",
        "duration": 30,
        "formats": [
            {"format_id": "sd", "ext": "mp4", "height": 480, "vcodec": "avc1", "acodec": "mp4a", "filesize": 2_000_000},
            {"format_id": "hd", "ext": "mp4", "height": 1080, "vcodec": "avc1", "acodec": "mp4a", "filesize": 6_000_000},
        ],
    }
    res = parse_facebook_info(info, "https://www.facebook.com/reel/123456")
    assert res.extra_metadata["Content Type"] == "Facebook Reel"
    assert res.video_options[0].height == 1080


def test_reddit_video_dash_merge_detected() -> None:
    info = {
        "id": "rd_1",
        "title": "Blender Render",
        "subreddit": "blender",
        "uploader": "artist42",
        "duration": 20,
        "formats": [
            {"format_id": "dash_audio", "ext": "mp4", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128, "filesize": 320_000},
            {"format_id": "dash_720", "ext": "mp4", "height": 720, "vcodec": "avc1", "acodec": "none", "filesize": 4_000_000},
        ],
    }
    res = parse_reddit_info(info, "https://www.reddit.com/r/blender/comments/rd_1/blender_render/")
    assert res.extra_metadata["Subreddit"] == "r/blender"
    assert res.extra_metadata["Author"] == "u/artist42"
    assert res.video_options[0].needs_ffmpeg_merge is True
    assert res.video_options[0].selector_string == "dash_720+dash_audio"
