"""Typed data models used by the pipeline."""

from dataclasses import dataclass, field
from typing import Any


@dataclass
class CreatorProfile:
    platform: str
    handle: str
    nickname: str = ""
    bio: str = ""
    followers: int | None = None
    following: int | None = None
    likes: int | None = None
    video_count: int | None = None
    verified: bool = False
    is_private: bool = False
    profile_image_url: str = ""
    external_link: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class Post:
    platform: str
    platform_post_id: str = ""
    url: str = ""
    caption: str = ""
    hashtags: list[str] = field(default_factory=list)
    published_at: str = ""
    likes: int | None = None
    comments: int | None = None
    shares: int | None = None
    views: int | None = None
    media_type: str = ""
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class Contact:
    contact_type: str
    contact_value: str
    source: str
    source_url: str = ""
    is_business_contact: bool = False


@dataclass
class Qualification:
    classification: str
    reason: str
    scores: dict[str, int]
    total_score: int
    nigeria_signals: list[str]
    content_signals: list[str]
    rejection_reason: str = ""
    qualified: bool = False
