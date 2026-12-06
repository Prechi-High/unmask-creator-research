"""Export the top production-ready creator/email leads for manual review."""

from __future__ import annotations

import csv
from pathlib import Path

from config import DB_PATH, MIN_FOLLOWERS, REQUIRE_PUBLIC_EMAIL_FOR_FINAL, TARGET_CREATOR_EMAILS


def export_review_queue(db, path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    email_clause = "" if REQUIRE_PUBLIC_EMAIL_FOR_FINAL else ""
    rows = db.conn.execute(
        f"""
        WITH latest_q AS (
            SELECT q.* FROM qualification_results q
            JOIN (SELECT creator_id, MAX(id) AS id FROM qualification_results GROUP BY creator_id) x
              ON x.id=q.id
        ), eligible AS (
            SELECT c.platform, c.handle, c.origin, c.followers, c.nickname, c.bio, c.external_link,
                   q.classification, q.total_score, q.reason, q.nigeria_signals, q.content_signals,
                   e.contact_value AS email, e.normalized_value AS normalized_email,
                   COALESCE(q.human_review_status, 'pending') AS review, c.id AS creator_id
            FROM creators c
            JOIN latest_q q ON q.creator_id=c.id
            JOIN contacts e ON e.creator_id=c.id AND e.contact_type='email'
            WHERE c.followers >= ? AND q.qualified=1 AND q.human_review_status='pending'
        ), deduped AS (
            SELECT eligible.*,
                   ROW_NUMBER() OVER (
                     PARTITION BY lower(trim(normalized_email))
                     ORDER BY total_score DESC, followers DESC, creator_id ASC
                   ) AS email_rank
            FROM eligible
        )
        SELECT platform, handle, origin, followers, nickname, bio, external_link,
               classification, total_score, reason, nigeria_signals, content_signals, email, review
        FROM deduped
        WHERE email_rank=1
        ORDER BY total_score DESC, followers DESC
        LIMIT ?
        """,
        (MIN_FOLLOWERS, TARGET_CREATOR_EMAILS),
    ).fetchall()

    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "handle", "platform", "class", "reason", "contact", "origin", "approved",
            "Platform", "Handle", "Followers", "Nickname", "Email", "Profile URL",
            "Class", "Score", "Reason", "Nigeria Signals", "Content Signals", "Review"
        ])
        for r in rows:
            profile_url = (
                f"https://www.tiktok.com/@{r['handle']}" if r["platform"] == "tiktok"
                else f"https://www.instagram.com/{r['handle']}/"
            )
            writer.writerow([
                r["handle"], r["platform"], r["classification"], r["reason"],
                r["email"], r["origin"], "",
                r["platform"], r["handle"], r["followers"], r["nickname"], r["email"],
                profile_url, r["classification"], r["total_score"], r["reason"],
                r["nigeria_signals"], r["content_signals"], r["review"]
            ])
    return len(rows)


def count_final_candidates(db_path: Path = DB_PATH) -> int:
    """Count unique, pending, qualified creator/email candidates above the follower floor.

    Initializes the SQLite schema when the batch is starting from an empty
    workspace, so ``python main.py --batch`` is safe on a fresh checkout.
    """
    from .database import Database
    Database(db_path).close()
    import sqlite3
    conn = sqlite3.connect(db_path)
    try:
        email_filter = "AND EXISTS (SELECT 1 FROM contacts e WHERE e.creator_id=c.id AND e.contact_type='email')" if REQUIRE_PUBLIC_EMAIL_FOR_FINAL else ""
        row = conn.execute(f"""
            SELECT COUNT(*) FROM (
                SELECT lower(trim(e.normalized_value)) AS email
                FROM creators c
                JOIN qualification_results q ON q.id=(SELECT MAX(q2.id) FROM qualification_results q2 WHERE q2.creator_id=c.id)
                JOIN contacts e ON e.creator_id=c.id AND e.contact_type='email'
                WHERE c.followers >= ? AND q.qualified=1 AND q.human_review_status='pending' {email_filter}
                GROUP BY lower(trim(e.normalized_value))
            )
        """, (MIN_FOLLOWERS,)).fetchone()
        return int(row[0] or 0)
    finally:
        conn.close()
