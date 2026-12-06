from __future__ import annotations

import csv
import json
from pathlib import Path

import main as pipeline_main
from config import MIN_FOLLOWERS
from src.database import Database
from src.models import Contact, CreatorProfile, Post, Qualification
from src.review_queue import count_final_candidates, export_review_queue


def _bundle(path: Path, handle: str, followers: int, email: str, good: bool = True) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    captions = [
        "Nigerian skincare serum review in Lagos #nigeria #skincare",
        "My sunscreen routine and product test",
        "GRWM with skincare favorites",
        "Honest moisturizer review and results",
        "Acne-safe routine and patch test",
        "Hyperpigmentation routine with serum",
    ]
    if not good:
        captions = ["Nigerian lifestyle vlog"] * 6
    payload = {
        "profile": {
            "nickname": handle,
            "bio": "Nigerian skincare creator in Lagos" if good else "Nigerian lifestyle creator",
            "followers": followers,
            "following": 100,
            "likes": 50000,
            "video_count": len(captions),
            "verified": False,
            "is_private": False,
            "external_link": "",
            "username": handle,
            "emails_found": [email],
        },
        "posts": [
            {
                "id": str(i),
                "caption": caption,
                "hashtags": ["nigeria", "skincare"] if good else [],
                "likes": 500,
                "comments": 20,
                "views": 5000,
                "media_type": "video",
            }
            for i, caption in enumerate(captions)
        ],
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_end_to_end_enforces_floor_email_and_dedup(tmp_path, monkeypatch):
    db_path = tmp_path / "db.sqlite"
    export_path = tmp_path / "queue.csv"
    db = Database(db_path)

    for i in range(502):
        profile = CreatorProfile(
            platform="tiktok",
            handle=f"creator{i}",
            nickname=f"Creator {i}",
            bio="Nigerian skincare creator in Lagos",
            followers=MIN_FOLLOWERS + i,
        )
        creator_id = db.upsert_creator(profile)
        post = Post(
            platform="tiktok",
            platform_post_id=f"p{i}",
            caption="Nigerian skincare serum review",
            likes=100,
        )
        db.insert_posts(creator_id, [post])
        db.add_contact(creator_id, Contact("email", f"creator{i}@example.com", "test", "", True), f"creator{i}@example.com")
        q = Qualification(
            classification="B",
            reason="test qualified",
            scores={"nigeria": 2, "relevance": 3, "product_content": 2, "content_quality": 3, "engagement": 1, "consistency": 1, "contact": 5},
            total_score=17,
            nigeria_signals=["Nigeria/Nigerian mention"],
            content_signals=[],
            qualified=True,
        )
        db.insert_qualification(creator_id, q, "test")

    # Same normalized email on another creator must still produce one queue row.
    creator_id = db.upsert_creator(CreatorProfile(platform="tiktok", handle="duplicate_email", followers=MIN_FOLLOWERS + 999))
    db.add_contact(creator_id, Contact("email", "Creator1@example.com", "test", "", True), "creator1@example.com")
    db.insert_qualification(creator_id, Qualification(
        classification="A", reason="higher score", scores={"nigeria": 5, "relevance": 5, "product_content": 5, "content_quality": 5, "engagement": 5, "consistency": 5, "contact": 5}, total_score=35,
        nigeria_signals=["Nigeria"], content_signals=[], qualified=True,
    ), "test")

    count = count_final_candidates(db_path)
    assert count == 502  # unique emails; duplicate creator shares creator1's email
    exported = export_review_queue(db, export_path)
    assert exported == 500
    rows = list(csv.DictReader(export_path.open(encoding="utf-8")))
    assert len(rows) == 500
    assert all(int(r["Followers"]) >= MIN_FOLLOWERS for r in rows)
    assert len({r["Email"].lower() for r in rows}) == 500
    db.close()


def test_batch_loop_stops_at_target_and_hasdata_stays_disabled(tmp_path, monkeypatch):
    root = tmp_path
    bundles = root / "bundles"
    discovery = root / "discovered.csv"
    db_path = root / "db.sqlite"
    queue = root / "queue.csv"
    logs = root / "logs"

    monkeypatch.setattr(pipeline_main, "DB_PATH", db_path)
    monkeypatch.setattr(pipeline_main, "REVIEW_QUEUE_PATH", queue)
    monkeypatch.setattr(pipeline_main, "LOG_DIR", logs)

    rows_by_page = {
        0: [
            {"platform": "tiktok", "handle": "goodone", "source": "open_search"},
            {"platform": "tiktok", "handle": "belowfloor", "source": "open_search"},
        ],
        1: [
            {"platform": "tiktok", "handle": "goodtwo", "source": "open_search"},
        ],
    }

    def fake_discover(*, max_results_per_query, delay, page):
        return rows_by_page.get(page, [])

    def fake_collect(platform, handle, raw_dir, bundles_dir, delay=2.0):
        path = bundles_dir / platform / f"{handle}.json"
        email = f"{handle}@example.com"
        _bundle(path, handle, MIN_FOLLOWERS if handle != "belowfloor" else MIN_FOLLOWERS - 1, email, good=True)
        return path

    monkeypatch.setattr(pipeline_main, "discover", fake_discover)
    monkeypatch.setattr(pipeline_main, "collect", fake_collect)

    result = pipeline_main.run_batch(
        handles_path=root / "handles.csv",
        bundles_dir=bundles,
        discovery_output=discovery,
        target_emails=2,
        pool_target=3,
        max_rounds=3,
        collect_open_source=True,
        delay=0,
    )

    assert result == 2
    assert discovery.exists()
    assert not any("hasdata" == r["source"] for r in csv.DictReader(discovery.open(encoding="utf-8")))
