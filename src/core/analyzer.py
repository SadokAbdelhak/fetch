"""Platform-agnostic media analyzer delegating to platform-specific adapters."""

from __future__ import annotations

import logging

from src.core.adapters import (
    BasePlatformAdapter,
    FacebookAdapter,
    InstagramAdapter,
    RedditAdapter,
    TikTokAdapter,
    TwitterAdapter,
    YouTubeAdapter,
)
from src.core.cache import MetadataCache
from src.core.models import MediaAnalysis, PlatformId
from src.core.platform_detector import validate_any_supported_url, validate_platform_url

logger = logging.getLogger(__name__)


class MediaAnalyzer:
    """Routes analysis requests to the matching platform adapter with memory + disk caching."""

    def __init__(self, cache: MetadataCache | None = None) -> None:
        self._cache = cache or MetadataCache()
        self._adapters: dict[PlatformId, BasePlatformAdapter] = {
            PlatformId.YOUTUBE: YouTubeAdapter(),
            PlatformId.TIKTOK: TikTokAdapter(),
            PlatformId.INSTAGRAM: InstagramAdapter(),
            PlatformId.TWITTER: TwitterAdapter(),
            PlatformId.FACEBOOK: FacebookAdapter(),
            PlatformId.REDDIT: RedditAdapter(),
        }

    def analyze(
        self,
        raw_url: str,
        platform: PlatformId,
        *,
        force_refresh: bool = False,
        allow_youtube_playlist: bool = True,
    ) -> MediaAnalysis:
        validated = validate_platform_url(
            raw_url,
            platform,
            allow_youtube_playlist=allow_youtube_playlist,
        )

        if not force_refresh:
            cached = self._cache.get(validated.cache_key)
            if cached is not None:
                logger.info("Cache hit for %s", validated.cache_key)
                return cached

        adapter = self._adapters[platform]
        logger.info("Analyzing %s URL: %s", platform.value, validated.canonical_url)
        analysis = adapter.analyze(validated)
        self._cache.set(validated.cache_key, analysis)
        logger.info(
            "Analyzed %s (%s): type=%s video_opts=%d audio_opts=%d images=%d carousel=%d playlist=%d",
            platform.value,
            analysis.media_id,
            analysis.media_type.value,
            len(analysis.video_options),
            len(analysis.audio_options),
            len(analysis.image_options),
            len(analysis.carousel_items),
            len(analysis.playlist_items),
        )
        return analysis

    def analyze_auto(self, raw_url: str, *, force_refresh: bool = False) -> MediaAnalysis:
        """Detect platform automatically and analyze the URL."""
        validated = validate_any_supported_url(raw_url)
        return self.analyze(
            validated.canonical_url,
            validated.platform,
            force_refresh=force_refresh,
        )
