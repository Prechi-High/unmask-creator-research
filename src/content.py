"""Post normalization and raw-data helpers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import Post


def save_raw(payload: Any, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")


def normalize_post(platform: str, raw: dict[str, Any]) -> Post:
    hashtags = raw.get("hashtags") or []
    if isinstance(hashtags, str):
        hashtags = [x.strip().lstrip("#") for x in hashtags.split(",") if x.strip()]
    return Post(
        platform=platform,
        platform_post_id=str(raw.get("id") or raw.get("post_id") or raw.get("video_id") or ""),
        url=str(raw.get("url") or raw.get("web_url") or ""),
        caption=str(raw.get("caption") or raw.get("description") or ""),
        hashtags=list(hashtags),
        published_at=str(raw.get("published_at") or raw.get("timestamp") or ""),
        likes=_num(raw.get("likes")),
        comments=_num(raw.get("comments")),
        shares=_num(raw.get("shares")),
        views=_num(raw.get("views") or raw.get("play_count")),
        media_type=str(raw.get("media_type") or ""),
        raw=raw,
    )


def _num(value: Any) -> int | None:
    try:
        return None if value is None else int(value)
    except (TypeError, ValueError):
        return None
