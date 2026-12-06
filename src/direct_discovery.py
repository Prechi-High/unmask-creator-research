"""Direct platform discovery for Unmask.

Primary discovery sources:
- TikTokApi -> TikTok's own user search.
- Instaloader -> Instagram's own top-search/profile results.
- pyktok is used during TikTok collection for user-page metadata when available.

No web search engine is used by this module.
"""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from typing import Any

DEFAULT_TIKTOK_QUERIES = [
    "Nigeria skincare creator",
    "Nigerian skincare",
    "Nigeria beauty creator",
    "Nigerian beauty",
    "Nigeria skincare review",
    "Nigeria beauty product review",
    "Lagos skincare creator",
    "Abuja skincare creator",
]

DEFAULT_INSTAGRAM_QUERIES = [
    "nigeria skincare",
    "nigerian skincare",
    "nigeria beauty",
    "nigerian beauty",
    "lagos skincare",
    "abuja skincare",
]


def _profile_row(platform: str, handle: str, query: str, url: str, **extra: Any) -> dict[str, str]:
    row = {
        "platform": platform,
        "handle": handle.lstrip("@"),
        "source": "direct_platform",
        "discovery_query": query,
        "profile_url": url,
    }
    row.update({k: str(v) for k, v in extra.items() if v is not None})
    return row


async def _tiktok_search(query: str, limit: int = 20) -> list[dict[str, str]]:
    from TikTokApi import TikTokApi

    rows: list[dict[str, str]] = []
    ms_token = os.getenv("TIKTOK_MS_TOKEN")
    async with TikTokApi() as api:
        kwargs = {
            "num_sessions": 1,
            "sleep_after": 3,
            "headless": True,
            "browser": os.getenv("TIKTOK_BROWSER", "chromium"),
        }
        if ms_token:
            kwargs["ms_tokens"] = [ms_token]
        await api.create_sessions(**kwargs)

        async for user in api.search.users(query, count=limit):
            data = getattr(user, "as_dict", None)
            if callable(data):
                data = data()
            if not isinstance(data, dict):
                data = getattr(user, "info", {}) or {}
            if not isinstance(data, dict):
                continue

            unique_id = (
                data.get("uniqueId")
                or data.get("unique_id")
                or data.get("username")
                or data.get("user", {}).get("uniqueId")
                if isinstance(data.get("user"), dict)
                else data.get("uniqueId") or data.get("unique_id") or data.get("username")
            )
            if not unique_id:
                continue
            nickname = data.get("nickname") or data.get("user", {}).get("nickname", "") if isinstance(data.get("user"), dict) else data.get("nickname", "")
            bio = data.get("signature") or data.get("user", {}).get("signature", "") if isinstance(data.get("user"), dict) else data.get("signature", "")
            rows.append(_profile_row(
                "tiktok", str(unique_id), query,
                f"https://www.tiktok.com/@{unique_id}",
                nickname=nickname,
                bio=bio,
                followers=(data.get("followerCount") or data.get("stats", {}).get("followerCount")) if isinstance(data.get("stats"), dict) else data.get("followerCount"),
            ))
    return rows


def _instagram_search(query: str, limit: int = 20) -> list[dict[str, str]]:
    import instaloader

    loader = instaloader.Instaloader(
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        save_metadata=False,
        quiet=True,
    )
    results = instaloader.TopSearchResults(loader.context, query)
    rows: list[dict[str, str]] = []
    for profile in results.get_profiles():
        if len(rows) >= limit:
            break
        rows.append(_profile_row(
            "instagram",
            profile.username,
            query,
            f"https://www.instagram.com/{profile.username}/",
            nickname=profile.full_name or "",
            bio=profile.biography or "",
            followers=getattr(profile, "followers", None),
        ))
    return rows


def discover_direct(
    tiktok_queries: list[str] | None = None,
    instagram_queries: list[str] | None = None,
    limit_per_query: int = 20,
    delay: float = 3.0,
) -> list[dict[str, str]]:
    """Search TikTok and Instagram directly and return deduplicated public profiles."""
    candidates: dict[tuple[str, str], dict[str, str]] = {}

    for query in tiktok_queries or DEFAULT_TIKTOK_QUERIES:
        try:
            rows = asyncio.run(_tiktok_search(query, limit_per_query))
        except RuntimeError:
            # Supports callers that already have an event loop.
            import threading
            box: dict[str, Any] = {}
            def runner() -> None:
                try:
                    box["rows"] = asyncio.run(_tiktok_search(query, limit_per_query))
                except BaseException as exc:
                    box["error"] = exc
            t = threading.Thread(target=runner, daemon=True)
            t.start()
            t.join()
            if "error" in box:
                raise box["error"]
            rows = box.get("rows", [])
        except Exception:
            rows = []
        for row in rows:
            key = (row["platform"], row["handle"].lower())
            candidates.setdefault(key, row)
        if delay:
            time.sleep(delay)

    for query in instagram_queries or DEFAULT_INSTAGRAM_QUERIES:
        try:
            rows = _instagram_search(query, limit_per_query)
        except Exception:
            rows = []
        for row in rows:
            key = (row["platform"], row["handle"].lower())
            candidates.setdefault(key, row)
        if delay:
            time.sleep(delay)

    return list(candidates.values())
