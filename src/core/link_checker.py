"""Rate-limit-aware Broken Link Checker distinguishing invalid, unavailable, and transient network errors."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Literal

import yt_dlp

from src.config import SOCKET_TIMEOUT_SECONDS
from src.core.models import PlatformId
from src.core.platform_detector import UrlValidationError, validate_any_supported_url

LinkAvailability = Literal["available", "unavailable", "invalid", "network_error"]


@dataclass(frozen=True)
class LinkCheckResult:
    url: str
    platform: PlatformId | None
    status: LinkAvailability
    title: str
    detail: str


class BrokenLinkChecker:
    """Politely verifies whether saved or pasted media URLs remain accessible."""

    def check_one(self, raw_url: str) -> LinkCheckResult:
        try:
            validated = validate_any_supported_url(raw_url)
        except UrlValidationError as exc:
            return LinkCheckResult(
                url=raw_url,
                platform=None,
                status="invalid",
                title="",
                detail=str(exc),
            )

        opts = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "extract_flat": "in_playlist" if validated.is_playlist else False,
            "noplaylist": not validated.is_playlist,
            "socket_timeout": min(12, SOCKET_TIMEOUT_SECONDS),
            "ignoreerrors": False,
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(validated.canonical_url, download=False)
            if not isinstance(info, dict):
                return LinkCheckResult(
                    url=validated.canonical_url,
                    platform=validated.platform,
                    status="unavailable",
                    title="",
                    detail="No metadata returned.",
                )
            return LinkCheckResult(
                url=validated.canonical_url,
                platform=validated.platform,
                status="available",
                title=str(info.get("title") or "Accessible Media"),
                detail="Accessible",
            )
        except Exception as exc:  # noqa: BLE001
            msg = str(exc).strip()
            lower = msg.lower()
            if any(
                k in lower
                for k in (
                    "timed out",
                    "timeout",
                    "failed to resolve",
                    "name resolution",
                    "connection",
                    "urlopen error",
                    "429",
                    "too many requests",
                    "rate-limit",
                    "503",
                    "502",
                )
            ):
                return LinkCheckResult(
                    url=validated.canonical_url,
                    platform=validated.platform,
                    status="network_error",
                    title="",
                    detail="Temporary network or rate-limit error (not necessarily deleted).",
                )
            return LinkCheckResult(
                url=validated.canonical_url,
                platform=validated.platform,
                status="unavailable",
                title="",
                detail=msg.removeprefix("ERROR:").strip() or "Unavailable or restricted",
            )

    def check_many(
        self,
        urls: list[str],
        *,
        delay_seconds: float = 0.65,
        should_stop: Callable[[], bool] | None = None,
        on_each: Callable[[int, LinkCheckResult], None] | None = None,
    ) -> list[LinkCheckResult]:
        results: list[LinkCheckResult] = []
        for idx, url in enumerate(urls):
            if should_stop and should_stop():
                break
            res = self.check_one(url)
            results.append(res)
            if on_each:
                on_each(idx, res)
            if idx + 1 < len(urls) and delay_seconds > 0:
                time.sleep(delay_seconds)
        return results
