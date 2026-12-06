"""Deterministic exclusion and duplicate checks."""

from __future__ import annotations

from dataclasses import dataclass
from . import database
from .models import CreatorProfile, Post
from config import BUSINESS_KEYWORDS, REJECT_KEYWORDS, MIN_FOLLOWERS


@dataclass
class FilterResult:
    allowed: bool
    reasons: list[str]


def _contains_any(text: str, keywords: tuple[str, ...]) -> list[str]:
    lower = (text or "").lower()
    return [k for k in keywords if k in lower]


def filter_creator(profile: CreatorProfile, posts: list[Post]) -> FilterResult:
    reasons: list[str] = []
    text = " ".join([profile.nickname, profile.bio] + [p.caption for p in posts]).lower()

    if profile.is_private:
        reasons.append("private account")

    if profile.followers is None:
        reasons.append("follower count unavailable")
    elif profile.followers < MIN_FOLLOWERS:
        reasons.append(f"below follower minimum ({MIN_FOLLOWERS:,})")

    business_hits = _contains_any(text, BUSINESS_KEYWORDS)
    if business_hits:
        reasons.append("possible business account: " + ", ".join(business_hits[:5]))

    reject_hits = _contains_any(text, REJECT_KEYWORDS)
    if reject_hits:
        reasons.append("reject keyword: " + ", ".join(reject_hits[:5]))

    return FilterResult(allowed=not reasons, reasons=reasons)


def already_contacted(db: database.Database, profile: CreatorProfile, emails: list[str]) -> bool:
    return db.is_previously_contacted(profile.platform, profile.handle, emails)
