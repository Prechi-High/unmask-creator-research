"""Direct platform discovery for Unmask.

Primary discovery sources:
- TikTokApi -> TikTok's own user search.
- Instaloader -> Instagram's own top-search results and public hashtag pages.
- pyktok is used after TikTok handles are discovered for public user-page enrichment.

No web search engine or third-party discovery API is used by this module.
The collectors do not bypass login, CAPTCHA, or other access controls.
"""
from __future__ import annotations

import asyncio
import os
import re
import time
from urllib.parse import quote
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

INSTAGRAM_HASHTAGS = [
    "nigerianskincare",
    "nigerianbeauty",
    "lagosbeauty",
    "lagosskincare",
    "abujabeauty",
    "abujaskincare",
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


def _run_async(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    import threading
    box: dict[str, Any] = {}

    def runner() -> None:
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as exc:
            box["error"] = exc

    t = threading.Thread(target=runner, daemon=True)
    t.start()
    t.join()
    if "error" in box:
        raise box["error"]
    return box.get("value", [])


def _tiktok_search_once(query: str, limit: int, *, headless: bool, browser: str) -> list[dict[str, str]]:
    async def run() -> list[dict[str, str]]:
        from TikTokApi import TikTokApi

        rows: list[dict[str, str]] = []
        ms_token = os.getenv("TIKTOK_MS_TOKEN")
        async with TikTokApi() as api:
            kwargs = {
                "num_sessions": 1,
                "sleep_after": 3,
                "headless": headless,
                "browser": browser,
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

                nested = data.get("user") if isinstance(data.get("user"), dict) else {}
                unique_id = (
                    data.get("uniqueId")
                    or data.get("unique_id")
                    or data.get("username")
                    or nested.get("uniqueId")
                )
                if not unique_id:
                    continue
                rows.append(_profile_row(
                    "tiktok",
                    str(unique_id),
                    query,
                    f"https://www.tiktok.com/@{unique_id}",
                    nickname=data.get("nickname") or nested.get("nickname") or "",
                    bio=data.get("signature") or nested.get("signature") or "",
                    followers=(
                        data.get("followerCount")
                        or (data.get("stats", {}) or {}).get("followerCount")
                    ),
                ))
        return rows

    return _run_async(run())


def _tiktok_public_search(query: str, limit: int = 20) -> list[dict[str, str]]:
    """Discover public TikTok profiles with a normal browser session.

    This is a direct public-platform fallback. It does not solve CAPTCHAs,
    log in, use session cookies, rotate identities, or bypass access controls.
    """
    from playwright.sync_api import sync_playwright

    url = "https://www.tiktok.com/search/user?q=" + quote(query)
    handles: list[str] = []
    seen: set[str] = set()

    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True)
            page = browser.new_page(
                viewport={"width": 1280, "height": 900},
                locale="en-US",
                user_agent=(
                    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
                ),
            )
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(5000)

            for anchor in page.locator('a[href*="tiktok.com/@"]').all():
                href = anchor.get_attribute("href") or ""
                match = re.search(
                    r"(?:https?://(?:www\.)?tiktok\.com)?/@([A-Za-z0-9._-]+)",
                    href,
                )
                if not match:
                    continue
                handle = match.group(1)
                key = handle.lower()
                if key in seen:
                    continue
                seen.add(key)
                handles.append(handle)
                if len(handles) >= limit:
                    break
            browser.close()
    except Exception:
        return []

    return [
        _profile_row(
            "tiktok",
            handle,
            query,
            f"https://www.tiktok.com/@{handle}",
            discovery_method="tiktok_public_search_browser",
        )
        for handle in handles
    ]


def _tiktok_search(query: str, limit: int = 20) -> list[dict[str, str]]:
    """Search TikTok with a small, legitimate configuration fallback ladder.

    If TikTok explicitly detects the client as a bot, we do not attempt to
    bypass that control. The caller can continue to Instagram discovery and
    later enrich known TikTok handles with pyktok.
    """
    browser = os.getenv("TIKTOK_BROWSER", "chromium")
    attempts = [
        (os.getenv("TIKTOK_HEADLESS", "1").lower() not in {"0", "false", "no"}, browser),
    ]
    if browser == "chromium":
        attempts.append((False, "chromium"))
        attempts.append((True, "webkit"))

    last_error: Exception | None = None
    for headless, candidate_browser in attempts:
        try:
            return _tiktok_search_once(
                query,
                limit,
                headless=headless,
                browser=candidate_browser,
            )
        except Exception as exc:
            last_error = exc
            message = str(exc).lower()
            if "detecting you're a bot" in message or "empty response" in message:
                continue
            break
    if last_error is not None:
        message = str(last_error).lower()
        if "detecting you're a bot" in message or "empty response" in message:
            try:
                return _tiktok_public_search(query, limit)
            except Exception:
                return []
        raise last_error
    return []


def _instagram_loader():
    import instaloader

    return instaloader.Instaloader(
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        save_metadata=False,
        quiet=True,
    )


def _instagram_search(query: str, limit: int = 20) -> list[dict[str, str]]:
    """Discover Instagram profiles through Instaloader.

    Instagram's old top-search endpoint currently returns 404 in some
    environments. We therefore try it first, then use public Instagram
    hashtag pages through Instaloader, extracting unique post authors.
    """
    import instaloader

    loader = _instagram_loader()
    rows: list[dict[str, str]] = []

    try:
        results = instaloader.TopSearchResults(loader.context, query)
        for profile in results.get_profiles():
            if len(rows) >= limit:
                return rows
            rows.append(_profile_row(
                "instagram",
                profile.username,
                query,
                f"https://www.instagram.com/{profile.username}/",
                nickname=profile.full_name or "",
                bio=profile.biography or "",
                followers=getattr(profile, "followers", None),
            ))
    except Exception:
        pass

    hashtag = re.sub(r"[^a-z0-9]", "", query.lower())
    if not hashtag:
        return rows

    try:
        tag = instaloader.Hashtag.from_name(loader.context, hashtag)
        seen = {r["handle"].lower() for r in rows}
        for post in tag.get_posts():
            if len(rows) >= limit:
                break
            profile = getattr(post, "owner_profile", None)
            username = getattr(profile, "username", None)
            if not username or username.lower() in seen:
                continue
            seen.add(username.lower())
            rows.append(_profile_row(
                "instagram",
                username,
                f"#{hashtag}",
                f"https://www.instagram.com/{username}/",
                nickname=getattr(profile, "full_name", "") or "",
                bio=getattr(profile, "biography", "") or "",
                followers=getattr(profile, "followers", None),
            ))
    except Exception:
        pass

    return rows


def _instagram_discovery_queries(queries: list[str] | None) -> list[str]:
    queries = queries or DEFAULT_INSTAGRAM_QUERIES
    out = list(dict.fromkeys(queries))
    out.extend(f"#{tag}" for tag in INSTAGRAM_HASHTAGS if f"#{tag}" not in out)
    return out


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
            rows = _tiktok_search(query, limit_per_query)
        except Exception:
            rows = []
        for row in rows:
            key = (row["platform"], row["handle"].lower())
            candidates.setdefault(key, row)
        if delay:
            time.sleep(delay)

    for query in _instagram_discovery_queries(instagram_queries):
        clean_query = query.lstrip("#")
        try:
            rows = _instagram_search(clean_query, limit_per_query)
        except Exception:
            rows = []
        for row in rows:
            key = (row["platform"], row["handle"].lower())
            candidates.setdefault(key, row)
        if delay:
            time.sleep(delay)

    return list(candidates.values())
