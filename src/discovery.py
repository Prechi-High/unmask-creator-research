"""Open-source creator discovery.

Discovery uses public web-search result pages fetched with requests. It does not
use HasData, paid APIs, login-only endpoints, or automated messaging.

The discovery layer is intentionally independent from qualification so another
source (including HasData later) can feed the same normalized pipeline.
"""
from __future__ import annotations

import csv
import re
import time
import logging
from pathlib import Path
from urllib.parse import quote, urlparse

import requests
from bs4 import BeautifulSoup

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/131 Safari/537.36"
LOGGER = logging.getLogger("unmask_creator_research.discovery")
CACHE_DIR = Path("data/cache/search")
CACHE_TTL_SECONDS = 86400


# Multiple narrow searches are used instead of repeatedly running one query.
# This gives the batch runner a real way to grow the candidate pool.
DEFAULT_QUERIES = [
    'site:tiktok.com/@ Nigeria skincare review creator',
    'site:tiktok.com/@ Nigeria skincare grwm creator',
    'site:tiktok.com/@ Nigeria skincare routine creator',
    'site:tiktok.com/@ Nigeria sunscreen review creator',
    'site:tiktok.com/@ Nigeria acne skincare creator',
    'site:tiktok.com/@ Nigeria beauty product review creator',
    'site:tiktok.com/@ Nigeria beauty grwm creator',
    'site:tiktok.com/@ Nigeria UGC skincare creator',
    'site:tiktok.com/@ Lagos skincare creator review',
    'site:tiktok.com/@ Abuja skincare creator review',
    'site:instagram.com/ Nigeria skincare creator review',
    'site:instagram.com/ Nigeria skincare grwm creator',
    'site:instagram.com/ Nigeria skincare routine creator',
    'site:instagram.com/ Nigeria sunscreen review creator',
    'site:instagram.com/ Nigeria acne skincare creator',
    'site:instagram.com/ Nigeria beauty product review creator',
    'site:instagram.com/ Nigeria beauty grwm creator',
    'site:instagram.com/ Nigeria UGC skincare creator',
    'site:instagram.com/ Lagos skincare creator review',
    'site:instagram.com/ Abuja skincare creator review',
]


def _search_ddg(query: str, max_results: int = 20, offset: int = 0) -> list[str]:
    """Fetch a public DuckDuckGo HTML result page with cache and instrumentation."""
    url = "https://html.duckduckgo.com/html/?q=" + quote(query)
    if offset:
        url += f"&s={offset}"
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    import hashlib, json, time as _time
    key = hashlib.sha256(url.encode()).hexdigest()
    cache = CACHE_DIR / f"{key}.json"
    if cache.exists() and _time.time() - cache.stat().st_mtime < CACHE_TTL_SECONDS:
        payload = json.loads(cache.read_text(encoding="utf-8"))
        LOGGER.info("request term=%r url=%s status=CACHE size=%d raw_results=%d parsed_results=%d", query, url, payload.get("size", 0), payload.get("raw_count", 0), len(payload.get("urls", [])))
        return payload.get("urls", [])[:max_results]
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=20)
        size = len(r.content)
        LOGGER.info("request term=%r url=%s status=%s size=%d", query, url, r.status_code, size)
        r.raise_for_status()
    except requests.RequestException as exc:
        LOGGER.error("request term=%r url=%s exception=%s:%s", query, url, type(exc).__name__, exc)
        raise
    soup = BeautifulSoup(r.text, "html.parser")
    anchors = soup.select("a.result__a")
    urls: list[str] = []
    for a in anchors[:max_results]:
        href = a.get("href") or ""
        if href:
            urls.append(href)
        else:
            LOGGER.warning("drop term=%r reason=missing_href", query)
    LOGGER.info("results term=%r raw_results=%d parsed_results=%d", query, len(anchors), len(urls))
    if not anchors or ("result" not in r.text.lower() and size < 5000):
        LOGGER.warning("unexpected_response term=%r body_preview=%r", query, r.text[:500])
    cache.write_text(json.dumps({"url": url, "size": size, "raw_count": len(anchors), "urls": urls}), encoding="utf-8")
    return urls


def _profile_from_url(url: str) -> tuple[str, str] | None:
    try:
        parsed = urlparse(url)
        host = parsed.netloc.lower().split(":")[0]
        path = parsed.path.strip("/")
    except Exception:
        return None

    if host.endswith("tiktok.com"):
        parts = path.split("/")
        if len(parts) == 1 and parts[0].startswith("@"):
            return "tiktok", parts[0][1:]
    if host.endswith("instagram.com"):
        parts = path.split("/")
        if len(parts) == 1 and parts[0] and not parts[0].startswith(("p", "reel", "explore")):
            if re.fullmatch(r"[A-Za-z0-9._-]{2,40}", parts[0]):
                return "instagram", parts[0]
    return None


def discover(
    queries: list[str] | None = None,
    max_results_per_query: int = 20,
    delay: float = 2.0,
    page: int = 0,
) -> list[dict[str, str]]:
    """Discover candidate public profiles from public search result pages.

    ``page`` is zero-based and maps to a search-result offset. The batch runner
    rotates through query variants and pages to grow its discovery pool.
    """
    candidates: dict[tuple[str, str], dict[str, str]] = {}
    queries = queries or DEFAULT_QUERIES
    offset = max(0, page) * max_results_per_query
    for query in queries:
        try:
            urls = _search_ddg(query, max_results=max_results_per_query, offset=offset)
        except requests.exceptions.ConnectionError:
            # If DNS/network access is unavailable, fail fast rather than
            # spending the whole batch timeout budget on every query.
            break
        except requests.RequestException:
            # A single HTTP/search failure should not abort the whole batch.
            urls = []
        except Exception:
            urls = []
        for url in urls:
            item = _profile_from_url(url)
            if not item:
                LOGGER.info("drop term=%r url=%s reason=not_public_profile_url", query, url)
                continue
            platform, handle = item
            key = (platform, handle.lower())
            if key in candidates:
                LOGGER.info("drop term=%r url=%s reason=duplicate_profile key=%s", query, url, key)
                continue
            candidates[key] = {
                "platform": platform,
                "handle": handle,
                "source": "open_search",
                "discovery_query": query,
                "profile_url": url,
            }
        if delay:
            time.sleep(delay)
    return list(candidates.values())


def save_candidates(rows: list[dict[str, str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = ["platform", "handle", "source", "discovery_query", "profile_url"]
    with path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def load_handles(path: Path) -> list[dict[str, str]]:
    """Load explicit handles/discovered candidates from CSV."""
    if not path.exists():
        return []
    rows = []
    with path.open("r", encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            platform = (row.get("platform") or "").strip().lower()
            handle = (row.get("handle") or "").strip().lstrip("@")
            source = (row.get("source") or "manual").strip().lower()
            if platform in {"tiktok", "instagram"} and handle:
                rows.append({"platform": platform, "handle": handle, "source": source})
    return rows
