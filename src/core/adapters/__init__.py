"""Platform-specific media extraction adapters."""

from src.core.adapters.base import AnalysisError, BasePlatformAdapter
from src.core.adapters.facebook import FacebookAdapter
from src.core.adapters.instagram import InstagramAdapter
from src.core.adapters.reddit import RedditAdapter
from src.core.adapters.tiktok import TikTokAdapter
from src.core.adapters.twitter import TwitterAdapter
from src.core.adapters.youtube import YouTubeAdapter

__all__ = [
    "AnalysisError",
    "BasePlatformAdapter",
    "FacebookAdapter",
    "InstagramAdapter",
    "RedditAdapter",
    "TikTokAdapter",
    "TwitterAdapter",
    "YouTubeAdapter",
]
