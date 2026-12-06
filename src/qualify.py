"""Rule-based creator qualification."""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone

from config import (
    MIN_POSTS_FOR_QUALIFICATION, MIN_SCORE_A, MIN_SCORE_B,
    NIGERIAN_CITIES, NIGERIAN_HASHTAGS, SKINCARE_KEYWORDS,
    PRODUCT_CONTENT_KEYWORDS,
)
from .models import CreatorProfile, Post, Qualification


def _text(profile: CreatorProfile, posts: list[Post]) -> str:
    return " ".join([
        profile.nickname, profile.bio,
        *(p.caption for p in posts),
        *(h for p in posts for h in p.hashtags),
    ]).lower()


def _score_nigeria(profile: CreatorProfile, posts: list[Post]) -> tuple[int, list[str]]:
    text = _text(profile, posts)
    signals = []
    if "nigeria" in text or "nigerian" in text:
        signals.append("Nigeria/Nigerian mention")
    for city in NIGERIAN_CITIES:
        if city in text:
            signals.append(f"city:{city}")
    for tag in NIGERIAN_HASHTAGS:
        if tag in text.replace("#", " "):
            signals.append(f"hashtag:{tag}")
    unique = list(dict.fromkeys(signals))
    return min(5, len(unique) + (1 if profile.platform == "instagram" and profile.external_link else 0)), unique


def _keyword_score(text: str, keywords: tuple[str, ...], cap: int = 5) -> int:
    return min(cap, sum(1 for k in keywords if k in text))


def _engagement_score(posts: list[Post], followers: int | None) -> int:
    if not posts or not followers or followers <= 0:
        return 0
    ratios = []
    for p in posts:
        if p.likes is not None:
            ratios.append(p.likes / followers)
    if not ratios:
        return 0
    avg = sum(ratios) / len(ratios)
    if avg >= 0.08: return 5
    if avg >= 0.04: return 4
    if avg >= 0.02: return 3
    if avg >= 0.01: return 2
    if avg >= 0.005: return 1
    return 0


def qualify(profile: CreatorProfile, posts: list[Post], has_contact: bool, rejection: str = "") -> Qualification:
    text = _text(profile, posts)
    nigeria, nigeria_signals = _score_nigeria(profile, posts)
    relevance = _keyword_score(text, SKINCARE_KEYWORDS)
    product = _keyword_score(text, PRODUCT_CONTENT_KEYWORDS)
    quality = 5 if len(posts) >= 20 else 4 if len(posts) >= 10 else 3 if len(posts) >= MIN_POSTS_FOR_QUALIFICATION else 1
    engagement = _engagement_score(posts, profile.followers)
    consistency = min(5, len(posts) // 6)
    contact = 5 if has_contact else 0

    scores = {
        "nigeria": nigeria,
        "relevance": relevance,
        "product_content": product,
        "content_quality": quality,
        "engagement": engagement,
        "consistency": consistency,
        "contact": contact,
    }
    total = sum(scores.values())

    if rejection:
        classification = "D"
        qualified = False
        reason = rejection
    elif nigeria < 2:
        classification = "D"
        qualified = False
        reason = "Insufficient Nigeria evidence."
        rejection = "insufficient Nigeria evidence"
    elif total >= MIN_SCORE_A and relevance >= 3 and product >= 2:
        classification = "A"
        qualified = True
        reason = "Strong Nigeria connection plus consistent relevant/product-focused content."
    elif total >= MIN_SCORE_B and relevance >= 2:
        classification = "B"
        qualified = True
        reason = "Potential beauty/product creator; human review recommended."
    elif relevance >= 1:
        classification = "C"
        qualified = False
        reason = "Some relevant content, but skincare/product content is not central."
    else:
        classification = "D"
        qualified = False
        reason = "Content relevance too weak."
        rejection = "low content relevance"

    return Qualification(
        classification=classification,
        reason=reason,
        scores=scores,
        total_score=total,
        nigeria_signals=nigeria_signals,
        content_signals=[],
        rejection_reason=rejection,
        qualified=qualified,
    )
