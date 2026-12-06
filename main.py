"""Run the first Unmask creator-research pass.

This first build is deliberately safe: it accepts explicit handles and
provider-normalized JSON rather than guessing unstable live scraping APIs.
HasData is preserved as a supported source. Use `source=hasdata` in the input
CSV when the handles came from HasData.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

from config import (DB_PATH, EXPORT_DIR, LOG_DIR, REVIEW_QUEUE_PATH, TEST_HANDLES_PATH,
                    CLASSIFIER_VERSION, DISCOVERY_POOL_TARGET, TARGET_CREATOR_EMAILS,
                    REQUIRE_PUBLIC_EMAIL_FOR_FINAL, ENABLE_HASDATA)
from src.database import Database, normalize_email
from src.logging_utils import configure_logging
from src.discovery import load_handles, discover, save_candidates
from src.profiles import normalize_profile
from src.content import normalize_post
from src.contacts import extract_contacts
from src.filters import filter_creator, already_contacted
from src.qualify import qualify
from src.review_queue import export_review_queue
from src.providers import collect, provider_health


def load_provider_bundle(path: Path) -> tuple[dict, list[dict]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload.get("profile", {}), payload.get("posts", [])


def run(handles_path: Path, bundles_dir: Path, collect_open_source: bool = False, delay: float = 2.0) -> None:
    logger = configure_logging(LOG_DIR / "pipeline.log")
    db = Database(DB_PATH)

    rows = load_handles(handles_path)
    if not rows:
        logger.info("No handles found in %s. Add rows before running the 20-creator test.", handles_path)
        db.close()
        return

    for row in rows:
        platform, handle = row["platform"], row["handle"]
        bundle = bundles_dir / platform / f"{handle.lstrip('@')}.json"
        try:
            source = row.get("source", "").lower()
            if source == "hasdata" and not ENABLE_HASDATA:
                logger.info("Skipping %s/%s: HasData is disabled", platform, handle)
                continue
            if collect_open_source and source != "hasdata" and not bundle.exists():
                try:
                    bundle = collect(platform, handle, Path("data/raw"), bundles_dir, delay=delay)
                    logger.info("Collected open-source bundle for %s/%s", platform, handle)
                except Exception as exc:
                    logger.exception("Open-source collection failed for %s/%s", platform, handle)
                    db.record_error("provider", str(exc), error_type=type(exc).__name__)
                    continue
            if not bundle.exists():
                logger.warning("Skipping %s/%s: provider bundle not found at %s", platform, handle, bundle)
                continue

            raw_profile, raw_posts = load_provider_bundle(bundle)
            profile = normalize_profile(platform, handle, raw_profile)
            posts = [normalize_post(platform, p) for p in raw_posts]

            creator_id = db.upsert_creator(profile, str(bundle), row.get("origin", "search"))
            db.insert_posts(creator_id, posts)

            contact_text = " ".join([
                profile.bio, profile.external_link,
                str(profile.raw.get("emails_found") or ""),
                *[p.caption for p in posts],
            ])
            contacts = extract_contacts(
                contact_text,
                source=row.get("source", "provider"),
                source_url=profile.external_link,
            )
            for contact in contacts:
                normalized = normalize_email(contact.contact_value) if contact.contact_type == "email" else contact.contact_value
                db.add_contact(creator_id, contact, normalized)

            emails = [c.contact_value for c in contacts if c.contact_type == "email"]
            if already_contacted(db, profile, emails):
                rejection = "already present in outreach history"
            else:
                rejection = ""

            filtered = filter_creator(profile, posts)
            if not filtered.allowed:
                rejection = "; ".join(filtered.reasons)

            has_public_email = any(c.contact_type == "email" for c in contacts)
            q = qualify(profile, posts, has_public_email, rejection=rejection)
            db.insert_qualification(creator_id, q, CLASSIFIER_VERSION)
            logger.info("%s/%s -> %s (%s)", platform, handle, q.classification, q.total_score)

        except Exception as exc:
            logger.exception("Failed %s/%s", platform, handle)
            db.record_error("main", str(exc), error_type=type(exc).__name__)

    count = export_review_queue(db, REVIEW_QUEUE_PATH)
    logger.info("Exported %s pending review rows to %s", count, REVIEW_QUEUE_PATH)
    db.close()


def run_batch(
    handles_path: Path,
    bundles_dir: Path,
    discovery_output: Path,
    target_emails: int = TARGET_CREATOR_EMAILS,
    pool_target: int = DISCOVERY_POOL_TARGET,
    max_rounds: int = 20,
    collect_open_source: bool = True,
    delay: float = 2.0,
) -> int:
    """Run resumable discovery + collection + qualification until the target queue is full.

    HasData is never invoked by this function. Rows marked as ``hasdata`` are
    treated as pre-collected bundles and are skipped by open-source collection.
    """
    from src.review_queue import count_final_candidates

    discovery_output.parent.mkdir(parents=True, exist_ok=True)
    all_rows: dict[tuple[str, str], dict[str, str]] = {}
    if discovery_output.exists():
        for row in load_handles(discovery_output):
            all_rows[(row["platform"], row["handle"].lower())] = row

    for round_no in range(1, max_rounds + 1):
        current = count_final_candidates(DB_PATH)
        if current >= target_emails:
            break

        previous_size = len(all_rows)
        needed = max(1, pool_target - len(all_rows))
        # Rotate query variants and result pages so each round can grow the pool.
        per_query = min(50, max(20, (needed + 19) // 20))
        rows = discover(
            max_results_per_query=per_query,
            delay=delay,
            page=round_no - 1,
        )
        for row in rows:
            all_rows[(row["platform"], row["handle"].lower())] = row
        save_candidates(list(all_rows.values()), discovery_output)

        run(handles_path=discovery_output, bundles_dir=bundles_dir,
            collect_open_source=collect_open_source, delay=delay)

        current = count_final_candidates(DB_PATH)
        if current >= target_emails:
            break
        # Stop only when discovery produces no new candidate handles.
        if not rows or len(all_rows) == previous_size:
            break

    return count_final_candidates(DB_PATH)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--handles", type=Path, default=TEST_HANDLES_PATH)
    parser.add_argument("--bundles", type=Path, default=Path("data/provider_bundles"))
    parser.add_argument("--collect-open-source", action="store_true", help="Collect public TikTok/Instagram pages without HasData")
    parser.add_argument("--discover", action="store_true", help="Discover public candidate profiles via open web search")
    parser.add_argument("--batch", action="store_true", help="Run resumable discovery -> collection -> qualification until target queue is full")
    parser.add_argument("--live-test", action="store_true", help="Run the safe internet-connected pilot (50 qualified public-email targets)")
    parser.add_argument("--preflight", action="store_true", help="Check Python, optional providers, folders, and network reachability")
    parser.add_argument("--target-emails", type=int, default=TARGET_CREATOR_EMAILS)
    parser.add_argument("--pool-target", type=int, default=DISCOVERY_POOL_TARGET)
    parser.add_argument("--discovery-output", type=Path, default=Path("inputs/discovered_handles.csv"))
    parser.add_argument("--max-results-per-query", type=int, default=20)
    parser.add_argument("--delay", type=float, default=2.0, help="Delay between public-page requests/searches")
    parser.add_argument("--provider-health", action="store_true", help="Show open-source provider availability without scraping")
    args = parser.parse_args()
    if args.preflight:
        from src.preflight import run_preflight
        print(json.dumps(run_preflight(), indent=2))
    elif args.provider_health:
        print(json.dumps(provider_health(), indent=2))
    elif args.live_test:
        test_handles = Path("inputs/live_test_handles.csv")
        test_output = Path("inputs/live_test_discovered.csv")
        final_count = run_batch(test_handles, args.bundles, test_output,
                                target_emails=50, pool_target=250, max_rounds=10,
                                collect_open_source=True, delay=args.delay)
        print(f"Live pilot qualified public-email candidates currently available: {final_count}")
    elif args.batch:
        final_count = run_batch(args.handles, args.bundles, args.discovery_output,
                                target_emails=args.target_emails, pool_target=args.pool_target,
                                collect_open_source=True, delay=args.delay)
        print(f"Qualified public-email candidates currently available: {final_count}")
    elif args.discover:
        rows = discover(max_results_per_query=args.max_results_per_query, delay=args.delay)
        save_candidates(rows, args.discovery_output)
        print(f"Discovered {len(rows)} unique public profile candidates -> {args.discovery_output}")
    else:
        run(args.handles, args.bundles, collect_open_source=args.collect_open_source, delay=args.delay)
