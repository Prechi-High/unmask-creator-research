"""SQLite persistence. Raw provider payloads are stored separately on disk."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS creators (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    handle TEXT NOT NULL,
    handle_normalized TEXT NOT NULL,
    nickname TEXT,
    bio TEXT,
    followers INTEGER,
    following INTEGER,
    likes INTEGER,
    video_count INTEGER,
    verified INTEGER,
    is_private INTEGER,
    profile_image_url TEXT,
    external_link TEXT,
    first_discovered_at TEXT NOT NULL,
    last_fetched_at TEXT,
    raw_profile_path TEXT,
    origin TEXT NOT NULL DEFAULT 'search',
    UNIQUE(platform, handle_normalized)
);

CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id INTEGER NOT NULL,
    platform TEXT NOT NULL,
    platform_post_id TEXT,
    url TEXT,
    caption TEXT,
    hashtags TEXT,
    published_at TEXT,
    likes INTEGER,
    comments INTEGER,
    shares INTEGER,
    views INTEGER,
    media_type TEXT,
    fetched_at TEXT NOT NULL,
    raw_post_path TEXT,
    FOREIGN KEY (creator_id) REFERENCES creators(id),
    UNIQUE(platform, platform_post_id)
);

CREATE TABLE IF NOT EXISTS contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id INTEGER NOT NULL,
    contact_type TEXT NOT NULL,
    contact_value TEXT NOT NULL,
    normalized_value TEXT NOT NULL,
    source TEXT NOT NULL,
    source_url TEXT,
    is_business_contact INTEGER,
    discovered_at TEXT NOT NULL,
    FOREIGN KEY (creator_id) REFERENCES creators(id),
    UNIQUE(creator_id, contact_type, normalized_value)
);

CREATE TABLE IF NOT EXISTS outreach_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT,
    handle TEXT,
    normalized_handle TEXT,
    email TEXT,
    normalized_email TEXT,
    contacted_at TEXT,
    campaign TEXT,
    status TEXT,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS suppression_list (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT,
    handle TEXT,
    normalized_handle TEXT,
    email TEXT,
    normalized_email TEXT,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(platform, normalized_handle, normalized_email)
);

CREATE TABLE IF NOT EXISTS qualification_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id INTEGER NOT NULL,
    classification TEXT NOT NULL,
    reason TEXT NOT NULL,
    nigeria_score INTEGER NOT NULL,
    relevance_score INTEGER NOT NULL,
    product_content_score INTEGER NOT NULL,
    content_quality_score INTEGER NOT NULL,
    engagement_score INTEGER NOT NULL,
    consistency_score INTEGER NOT NULL,
    contact_score INTEGER NOT NULL,
    total_score INTEGER NOT NULL,
    nigeria_signals TEXT,
    content_signals TEXT,
    rejection_reason TEXT,
    qualified INTEGER NOT NULL,
    classified_at TEXT NOT NULL,
    classifier_version TEXT NOT NULL,
    human_review_status TEXT,
    FOREIGN KEY (creator_id) REFERENCES creators(id)
);

CREATE TABLE IF NOT EXISTS pipeline_errors (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    creator_id INTEGER,
    stage TEXT NOT NULL,
    error_type TEXT,
    message TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    FOREIGN KEY (creator_id) REFERENCES creators(id)
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_handle(handle: str) -> str:
    handle = handle.strip().lstrip("@").lower()
    return handle


def normalize_gmail(email: str) -> str:
    """Normalize Gmail/Googlemail addresses for duplicate matching."""
    email = email.strip().lower()
    local, sep, domain = email.partition("@")
    if not sep:
        return email
    local = local.split("+", 1)[0]
    if domain in {"gmail.com", "googlemail.com"}:
        local = local.replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def normalize_email(email: str) -> str:
    return normalize_gmail(email)


class Database:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        columns = {r["name"] for r in self.conn.execute("PRAGMA table_info(creators)").fetchall()}
        if "origin" not in columns:
            self.conn.execute("ALTER TABLE creators ADD COLUMN origin TEXT NOT NULL DEFAULT 'search'")
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def record_error(self, stage: str, message: str, creator_id: int | None = None, error_type: str = "") -> None:
        self.conn.execute(
            "INSERT INTO pipeline_errors (creator_id, stage, error_type, message, occurred_at) VALUES (?, ?, ?, ?, ?)",
            (creator_id, stage, error_type, message, utc_now()),
        )
        self.conn.commit()

    def upsert_creator(self, profile, raw_profile_path: str = "", origin: str = "search") -> int:
        h = normalize_handle(profile.handle)
        now = utc_now()
        self.conn.execute(
            """INSERT INTO creators
            (platform, handle, handle_normalized, nickname, bio, followers, following,
             likes, video_count, verified, is_private, profile_image_url, external_link,
             first_discovered_at, last_fetched_at, raw_profile_path, origin)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(platform, handle_normalized) DO UPDATE SET
              nickname=excluded.nickname, bio=excluded.bio, followers=excluded.followers,
              following=excluded.following, likes=excluded.likes, video_count=excluded.video_count,
              verified=excluded.verified, is_private=excluded.is_private,
              profile_image_url=excluded.profile_image_url, external_link=excluded.external_link,
              last_fetched_at=excluded.last_fetched_at, raw_profile_path=excluded.raw_profile_path, origin=excluded.origin""",
            (profile.platform, profile.handle, h, profile.nickname, profile.bio,
             profile.followers, profile.following, profile.likes, profile.video_count,
             int(profile.verified), int(profile.is_private), profile.profile_image_url,
             profile.external_link, now, now, raw_profile_path, origin if origin in {"search", "seed"} else "search"),
        )
        self.conn.commit()
        return int(self.conn.execute(
            "SELECT id FROM creators WHERE platform=? AND handle_normalized=?",
            (profile.platform, h)
        ).fetchone()["id"])

    def insert_posts(self, creator_id: int, posts: Iterable, raw_paths: dict[str, str] | None = None) -> None:
        raw_paths = raw_paths or {}
        now = utc_now()
        for p in posts:
            self.conn.execute(
                """INSERT INTO posts
                (creator_id, platform, platform_post_id, url, caption, hashtags, published_at,
                 likes, comments, shares, views, media_type, fetched_at, raw_post_path)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(platform, platform_post_id) DO UPDATE SET
                  caption=excluded.caption, hashtags=excluded.hashtags, published_at=excluded.published_at,
                  likes=excluded.likes, comments=excluded.comments, shares=excluded.shares,
                  views=excluded.views, media_type=excluded.media_type, fetched_at=excluded.fetched_at,
                  raw_post_path=excluded.raw_post_path""",
                (creator_id, p.platform, p.platform_post_id, p.url, p.caption,
                 ",".join(p.hashtags), p.published_at, p.likes, p.comments, p.shares,
                 p.views, p.media_type, now, raw_paths.get(p.platform_post_id, "")),
            )
        self.conn.commit()

    def add_contact(self, creator_id: int, contact, normalized_value: str) -> None:
        self.conn.execute(
            """INSERT OR IGNORE INTO contacts
            (creator_id, contact_type, contact_value, normalized_value, source,
             source_url, is_business_contact, discovered_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (creator_id, contact.contact_type, contact.contact_value, normalized_value,
             contact.source, contact.source_url, int(contact.is_business_contact), utc_now()),
        )
        self.conn.commit()

    def is_previously_contacted(self, platform: str, handle: str, emails: list[str]) -> bool:
        nh = normalize_handle(handle)
        normalized_emails = [normalize_email(e) for e in emails if e]
        placeholders = ",".join("?" for _ in normalized_emails) or "NULL"
        handle_args = (nh, nh)
        if self.conn.execute(
            "SELECT 1 FROM outreach_history WHERE normalized_handle=? LIMIT 1", (nh,)
        ).fetchone() or self.conn.execute(
            "SELECT 1 FROM suppression_list WHERE normalized_handle=? LIMIT 1", (nh,)
        ).fetchone():
            return True
        if normalized_emails:
            if self.conn.execute(
                f"SELECT 1 FROM outreach_history WHERE normalized_email IN ({placeholders}) LIMIT 1", normalized_emails
            ).fetchone():
                return True
            if self.conn.execute(
                f"SELECT 1 FROM suppression_list WHERE normalized_email IN ({placeholders}) LIMIT 1", normalized_emails
            ).fetchone():
                return True
        return False

    def insert_qualification(self, creator_id: int, q, classifier_version: str) -> None:
        s = q.scores
        self.conn.execute(
            """INSERT INTO qualification_results
            (creator_id, classification, reason, nigeria_score, relevance_score,
             product_content_score, content_quality_score, engagement_score,
             consistency_score, contact_score, total_score, nigeria_signals,
             content_signals, rejection_reason, qualified, classified_at,
             classifier_version, human_review_status)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (creator_id, q.classification, q.reason, s["nigeria"], s["relevance"],
             s["product_content"], s["content_quality"], s["engagement"],
             s["consistency"], s["contact"], q.total_score,
             "|".join(q.nigeria_signals), "|".join(q.content_signals),
             q.rejection_reason, int(q.qualified), utc_now(), classifier_version, "pending"),
        )
        self.conn.commit()
