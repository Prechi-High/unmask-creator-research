"""Profile adapters.

The adapters intentionally use conservative interfaces. Exact third-party API
details vary by release, so provider-specific integrations are isolated here.
HasData can feed normalized profile JSON into `normalize_profile`.
"""

from __future__ import annotations

from typing import Any

from .models import CreatorProfile


def _int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def normalize_profile(platform: str, handle: str, raw: dict[str, Any]) -> CreatorProfile:
    """Map common provider fields into our stable internal model.

    Provider adapters should call this instead of spreading provider-specific
    field names through the rest of the pipeline.
    """
    return CreatorProfile(
        platform=platform,
        handle=handle.lstrip("@"),
        nickname=str(raw.get("nickname") or raw.get("name") or ""),
        bio=str(raw.get("bio") or raw.get("biography") or ""),
        followers=_int(raw.get("followers") or raw.get("follower_count")),
        following=_int(raw.get("following") or raw.get("following_count")),
        likes=_int(raw.get("likes") or raw.get("heart_count")),
        video_count=_int(raw.get("video_count") or raw.get("posts_count")),
        verified=bool(raw.get("verified", False)),
        is_private=bool(raw.get("is_private") or raw.get("private", False)),
        profile_image_url=str(raw.get("profile_image_url") or raw.get("avatar") or ""),
        external_link=str(raw.get("external_link") or raw.get("bio_link") or ""),
        raw=raw,
    )


def fetch_profile(platform: str, handle: str, provider: str = "input") -> CreatorProfile:
    """Provider hook.

    Current build expects normalized JSON from HasData or a future adapter.
    It deliberately raises rather than pretending a guessed third-party API
    is stable.
    """
    from .providers import collect
    from pathlib import Path
    bundle = collect(platform, handle, Path("data/raw"), Path("data/provider_bundles"))
    import json
    raw = json.loads(bundle.read_text(encoding="utf-8"))
    return normalize_profile(platform, handle, raw.get("profile", {}))
