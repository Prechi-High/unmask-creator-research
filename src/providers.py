"""Direct public-platform provider adapters.

Primary:
- Instagram: Instaloader
- TikTok: TikTokApi
- TikTok enrichment/fallback: pyktok
- Last-resort public HTML parsing: requests/BeautifulSoup or Scrapling

No HasData calls are made here.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
EMAIL_RE = re.compile(r"[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}", re.I)


def _int(v: Any) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(str(v).replace(",", ""))
    except Exception:
        return None


def _edge_count(v: Any) -> Any:
    return v.get("count") if isinstance(v, dict) else v


def _caption_text(v: Any) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, dict):
        return str(v.get("text") or "")
    return ""


def _extract_emails(text: str) -> list[str]:
    return list(dict.fromkeys(EMAIL_RE.findall(text)))


def _walk(obj: Any):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def _json_scripts(html: str) -> list[Any]:
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for s in soup.find_all("script"):
        raw = (s.string or s.get_text() or "").strip()
        if not raw or raw[0] not in "[{":
            continue
        try:
            out.append(json.loads(raw))
        except Exception:
            continue
    return out


def _first_dict(scripts: list[Any], keys: set[str]) -> dict[str, Any]:
    for root in scripts:
        for d in _walk(root):
            if keys.intersection(d.keys()):
                return d
    return {}


def _save_raw(raw_dir: Path, platform: str, handle: str, payload: dict[str, Any]) -> None:
    path = raw_dir / platform / f"{handle.lstrip('@')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def _save_bundle(bundles_dir: Path, platform: str, handle: str, payload: dict[str, Any]) -> Path:
    path = bundles_dir / platform / f"{handle.lstrip('@')}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _request_html(url: str, timeout: int = 25) -> tuple[str, dict[str, str], int]:
    r = requests.get(url, headers={"User-Agent": UA, "Accept-Language": "en-US,en;q=0.9"}, timeout=timeout)
    r.raise_for_status()
    return r.text, dict(r.headers), r.status_code


def _scrapling_html(url: str, timeout_ms: int = 30000) -> tuple[str, dict[str, str], int]:
    from scrapling.fetchers import Fetcher
    page = Fetcher.get(url, stealthy_headers=True, timeout=timeout_ms)
    body = page.body
    if isinstance(body, bytes):
        body = body.decode("utf-8", errors="replace")
    return str(body), {}, int(getattr(page, "status", 200))


def _fetch_html(url: str) -> tuple[str, dict[str, str], int, str]:
    errors = []
    try:
        html, headers, status = _scrapling_html(url)
        return html, headers, status, "scrapling"
    except Exception as exc:
        errors.append(f"scrapling:{type(exc).__name__}:{exc}")
    try:
        html, headers, status = _request_html(url)
        return html, headers, status, "requests_bs4"
    except Exception as exc:
        errors.append(f"requests:{type(exc).__name__}:{exc}")
    raise RuntimeError("all HTML collectors failed: " + " | ".join(errors))


def _payload(platform: str, handle: str, url: str, profile: dict[str, Any],
             posts: list[dict[str, Any]], source: str, status: int = 200) -> dict[str, Any]:
    return {
        "platform": platform,
        "handle": handle,
        "url": url,
        "profile": profile,
        "posts": posts[:30],
        "provider": {"source": source, "fallback": source in {"scrapling", "requests_bs4"}},
        "http": {"status": status},
    }


def _instaloader_collect(handle: str) -> dict[str, Any]:
    import instaloader
    loader = instaloader.Instaloader(
        download_pictures=False, download_videos=False,
        download_video_thumbnails=False, save_metadata=False,
        compress_json=False, quiet=True,
    )
    profile = instaloader.Profile.from_username(loader.context, handle)
    posts = []
    for post in profile.get_posts():
        if len(posts) >= 30:
            break
        posts.append({
            "id": str(post.mediaid),
            "url": f"https://www.instagram.com/p/{post.shortcode}/",
            "caption": post.caption or "",
            "published_at": str(getattr(post, "date_utc", "") or ""),
            "likes": _int(getattr(post, "likes", None)),
            "comments": _int(getattr(post, "comments", None)),
            "views": _int(getattr(post, "video_view_count", None)),
            "media_type": "video" if getattr(post, "is_video", False) else "image",
        })
    bio = profile.biography or ""
    return _payload("instagram", handle, f"https://www.instagram.com/{handle}/", {
        "nickname": profile.full_name or "",
        "bio": bio,
        "followers": _int(profile.followers),
        "following": _int(profile.followees),
        "posts_count": _int(profile.mediacount),
        "verified": bool(getattr(profile, "is_verified", False)),
        "is_private": bool(profile.is_private),
        "profile_image_url": str(getattr(profile, "profile_pic_url", "") or ""),
        "external_link": str(getattr(profile, "external_url", "") or ""),
        "username": profile.username,
        "emails_found": _extract_emails(bio + " " + str(getattr(profile, "external_url", "") or "")),
    }, posts, "instaloader")


def collect_instagram(handle: str, raw_dir: Path, bundles_dir: Path, delay: float = 3.0) -> Path:
    handle = handle.lstrip("@")
    errors = []
    payload = None
    try:
        payload = _instaloader_collect(handle)
    except Exception as exc:
        errors.append(f"instaloader:{type(exc).__name__}:{exc}")

    if payload is None:
        try:
            html, _, status, source = _fetch_html(f"https://www.instagram.com/{handle}/")
            scripts = _json_scripts(html)
            profile = _first_dict(scripts, {"username", "biography", "edge_followed_by", "follower_count"})
            if not profile:
                soup = BeautifulSoup(html, "html.parser")
                title = soup.title.get_text(" ", strip=True) if soup.title else ""
                desc = (soup.find("meta", attrs={"property": "og:description"}) or {}).get("content", "")
                profile = {"username": handle, "full_name": title, "biography": desc}
            payload = _payload("instagram", handle, f"https://www.instagram.com/{handle}/", {
                "nickname": profile.get("full_name") or "",
                "bio": profile.get("biography") or profile.get("bio") or "",
                "followers": _int(profile.get("follower_count") or _edge_count(profile.get("edge_followed_by"))),
                "following": _int(profile.get("following_count") or _edge_count(profile.get("edge_follow"))),
                "posts_count": _int(profile.get("media_count") or _edge_count(profile.get("edge_owner_to_timeline_media"))),
                "verified": bool(profile.get("is_verified")),
                "is_private": bool(profile.get("is_private")),
                "profile_image_url": str(profile.get("profile_pic_url") or ""),
                "external_link": str(profile.get("external_url") or ""),
                "username": handle,
                "emails_found": _extract_emails(html),
            }, [], source, status)
        except Exception as exc:
            errors.append(f"html:{type(exc).__name__}:{exc}")

    if payload is None:
        raise RuntimeError("Instagram collectors failed: " + " | ".join(errors))
    payload["provider"]["attempt_errors"] = errors
    _save_raw(raw_dir, "instagram", handle, payload)
    path = _save_bundle(bundles_dir, "instagram", handle, payload)
    time.sleep(delay)
    return path


async def _tiktok_api_collect_async(handle: str) -> dict[str, Any]:
    from TikTokApi import TikTokApi
    import os

    async with TikTokApi() as api:
        kwargs = {
            "num_sessions": 1,
            "sleep_after": 3,
            "headless": True,
            "browser": os.getenv("TIKTOK_BROWSER", "chromium"),
        }
        token = os.getenv("TIKTOK_MS_TOKEN")
        if token:
            kwargs["ms_tokens"] = [token]
        await api.create_sessions(**kwargs)

        user = api.user(username=handle)
        info = await user.info()
        data = info.get("userInfo", info) if isinstance(info, dict) else {}
        u = data.get("user", data) if isinstance(data, dict) else {}
        stats = data.get("stats", {}) if isinstance(data, dict) else {}
        videos = []
        try:
            async for video in user.videos(count=30):
                d = getattr(video, "as_dict", {}) or {}
                vs = d.get("stats", {}) or {}
                vid = str(d.get("id", ""))
                videos.append({
                    "id": vid,
                    "url": f"https://www.tiktok.com/@{handle}/video/{vid}",
                    "caption": d.get("desc", ""),
                    "published_at": str(d.get("createTime") or ""),
                    "likes": _int(vs.get("diggCount")),
                    "comments": _int(vs.get("commentCount")),
                    "shares": _int(vs.get("shareCount")),
                    "views": _int(vs.get("playCount")),
                    "media_type": "video",
                })
        except Exception:
            pass
        return _payload("tiktok", handle, f"https://www.tiktok.com/@{handle}", {
            "nickname": u.get("nickname") or "",
            "bio": u.get("signature") or "",
            "followers": _int(stats.get("followerCount")),
            "following": _int(stats.get("followingCount")),
            "likes": _int(stats.get("heartCount")),
            "video_count": _int(stats.get("videoCount")),
            "verified": bool(u.get("verified")),
            "is_private": bool(u.get("privateAccount")),
            "profile_image_url": str(u.get("avatarLarger") or u.get("avatarMedium") or ""),
            "external_link": str((u.get("bioLink") or {}).get("link", "") if isinstance(u.get("bioLink"), dict) else ""),
            "username": handle,
            "emails_found": [],
        }, videos, "tiktok_api")


def _run_async(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    import threading
    box: dict[str, Any] = {}
    def runner():
        try:
            box["value"] = asyncio.run(coro)
        except BaseException as exc:
            box["error"] = exc
    t = threading.Thread(target=runner, daemon=True)
    t.start()
    t.join()
    if "error" in box:
        raise box["error"]
    return box["value"]


def _pyktok_enrich(handle: str) -> list[dict[str, Any]]:
    from src.pyktok_adapter import collect_user_page
    rows = collect_user_page(handle, limit=30)
    posts = []
    for row in rows:
        url = row.get("video_url") or row.get("url") or row.get("Video URL") or ""
        if not url:
            continue
        posts.append({
            "id": str(row.get("video_id") or row.get("id") or ""),
            "url": url,
            "caption": str(row.get("desc") or row.get("description") or row.get("text") or ""),
            "published_at": str(row.get("create_time") or row.get("createTime") or ""),
            "likes": _int(row.get("digg_count") or row.get("likes")),
            "comments": _int(row.get("comment_count") or row.get("comments")),
            "shares": _int(row.get("share_count") or row.get("shares")),
            "views": _int(row.get("play_count") or row.get("views")),
            "media_type": "video",
        })
    return posts


def _tiktok_html_collect(handle: str) -> dict[str, Any]:
    url = f"https://www.tiktok.com/@{handle}"
    html, _, status, source = _fetch_html(url)
    scripts = _json_scripts(html)
    profile = _first_dict(scripts, {"uniqueId", "nickname", "signature", "followerCount"})
    if not profile:
        soup = BeautifulSoup(html, "html.parser")
        title = soup.title.get_text(" ", strip=True) if soup.title else ""
        profile = {"uniqueId": handle, "nickname": title}
    posts = []
    for root in scripts:
        for d in _walk(root):
            vid, desc = d.get("id"), d.get("desc")
            if vid and desc is not None and ("stats" in d or "video" in d):
                stats = d.get("stats") or {}
                posts.append({
                    "id": str(vid),
                    "url": f"https://www.tiktok.com/@{handle}/video/{vid}",
                    "caption": str(desc),
                    "published_at": str(d.get("createTime") or ""),
                    "likes": _int(stats.get("diggCount")),
                    "comments": _int(stats.get("commentCount")),
                    "shares": _int(stats.get("shareCount")),
                    "views": _int(stats.get("playCount")),
                    "media_type": "video",
                })
    return _payload("tiktok", handle, url, {
        "nickname": profile.get("nickname") or "",
        "bio": profile.get("signature") or profile.get("bio") or "",
        "followers": _int(profile.get("followerCount")),
        "following": _int(profile.get("followingCount")),
        "likes": _int(profile.get("heartCount") or profile.get("heart")),
        "video_count": _int(profile.get("videoCount")),
        "verified": bool(profile.get("verified")),
        "is_private": bool(profile.get("privateAccount")),
        "profile_image_url": str(profile.get("avatarLarger") or profile.get("avatarMedium") or ""),
        "external_link": str(profile.get("bioLink", {}).get("link") if isinstance(profile.get("bioLink"), dict) else profile.get("bioLink") or ""),
        "username": handle,
        "emails_found": _extract_emails(html),
    }, posts, source, status)


def collect_tiktok(handle: str, raw_dir: Path, bundles_dir: Path, delay: float = 3.0) -> Path:
    handle = handle.lstrip("@")
    errors = []
    payload = None

    try:
        payload = _run_async(_tiktok_api_collect_async(handle))
    except Exception as exc:
        errors.append(f"tiktok_api:{type(exc).__name__}:{exc}")

    if payload is not None:
        try:
            pyktok_posts = _pyktok_enrich(handle)
            if pyktok_posts:
                payload["posts"] = pyktok_posts[:30]
                payload["provider"]["pyktok_enriched"] = True
        except Exception as exc:
            errors.append(f"pyktok:{type(exc).__name__}:{exc}")

    if payload is None:
        try:
            payload = _payload(
                "tiktok", handle, f"https://www.tiktok.com/@{handle}",
                {"username": handle, "nickname": "", "bio": "", "followers": None,
                 "following": None, "likes": None, "video_count": None,
                 "verified": False, "is_private": False, "profile_image_url": "",
                 "external_link": "", "emails_found": []},
                _pyktok_enrich(handle), "pyktok",
            )
        except Exception as exc:
            errors.append(f"pyktok:{type(exc).__name__}:{exc}")

    if payload is None:
        try:
            payload = _tiktok_html_collect(handle)
        except Exception as exc:
            errors.append(f"html:{type(exc).__name__}:{exc}")

    if payload is None:
        raise RuntimeError("TikTok collectors failed: " + " | ".join(errors))

    payload["provider"]["attempt_errors"] = errors
    _save_raw(raw_dir, "tiktok", handle, payload)
    path = _save_bundle(bundles_dir, "tiktok", handle, payload)
    time.sleep(delay)
    return path


def provider_health() -> dict[str, Any]:
    installed = {}
    for name in ("instaloader", "TikTokApi", "pyktok", "scrapling", "playwright"):
        try:
            __import__(name)
            installed[name] = True
        except Exception:
            installed[name] = False
    return {
        "hasdata_enabled": False,
        "providers": {
            "instagram": ["instaloader"],
            "tiktok": ["tiktok_api", "pyktok"],
            "fallback_html": ["scrapling", "requests_bs4"],
        },
        "installed": installed,
    }


def collect(platform: str, handle: str, raw_dir: Path, bundles_dir: Path, delay: float = 3.0) -> Path:
    if platform == "instagram":
        return collect_instagram(handle, raw_dir, bundles_dir, delay)
    if platform == "tiktok":
        return collect_tiktok(handle, raw_dir, bundles_dir, delay)
    raise ValueError(f"Unsupported platform: {platform}")
