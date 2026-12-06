# Unmask Creator Research Pipeline

A conservative, local-first creator research pipeline for Unmask.

## Important architecture decision

**HasData is NOT removed.** HasData remains a supported research source.

This repository separates:
1. collection/provider data,
2. normalization,
3. local SQLite storage,
4. deterministic qualification,
5. human review.

That means HasData data can be imported alongside free/open-source collector data without changing the qualification system.

## Current open-source status

The pipeline is configured for production-style batches while remaining safe to test locally. It does **not**
guess unstable third-party scraping APIs.

Put normalized provider bundles here:

`data/provider_bundles/<platform>/<handle>.json`

Example:

```json
{
  "profile": {
    "nickname": "Example Creator",
    "bio": "Nigerian beauty creator",
    "followers": 12000,
    "following": 300,
    "likes": 900000,
    "video_count": 80,
    "verified": false,
    "is_private": false,
    "profile_image_url": "https://...",
    "external_link": "https://..."
  },
  "posts": [
    {
      "id": "123",
      "url": "https://www.tiktok.com/@example/video/123",
      "caption": "My skincare routine",
      "hashtags": ["skincare", "nigeria"],
      "published_at": "2026-12-01T10:00:00Z",
      "likes": 800,
      "comments": 40,
      "shares": 12,
      "views": 9000,
      "media_type": "video"
    }
  ]
}
```

## Input

Edit `inputs/test_handles.csv`:

```csv
platform,handle,source
tiktok,creator_handle,hasdata
instagram,creator_handle,hasdata
```

Do not invent handles for production. Use your real 20-creator test set.

## Run

```bash
python -m venv .venv
# activate the environment
pip install -r requirements.txt
python main.py
```

The first run will create:

- `data/unmask_creators.db`
- `logs/pipeline.log`
- `data/exports/review_queue.csv`

## Qualification

Classes:
- A: strong
- B: potential
- C: weak
- D: reject

The classifier uses multiple signals and stores the reasons and component scores.
Rules live in `config.py`.

## Duplicate checking

Handles are normalized to lowercase without `@`.

Gmail normalization:
- lowercase
- remove dots from local part
- strip everything after `+`

A matching handle or normalized email in `outreach_history` means the creator
should not be contacted.

## No automatic outreach

This project never sends DMs or emails. The review queue is for manual approval.

## Provider notes

### Instaloader
Instaloader is a free/open-source Python Instagram metadata/media tool.
Its current documentation supports profile and post metadata retrieval. It can
also encounter Instagram rate limits/login requirements, so the adapter should
be treated as best-effort.

### TikTokApi
TikTokApi is an unofficial wrapper and requires Playwright installation.
TikTok changes frequently, so failures are expected and must be isolated in
the provider adapter rather than spread through the pipeline.

### pyktok
The currently maintained repository found during project setup is a small
self-hosted TikTok viewing proxy built around yt-dlp. It is **not** a drop-in
TikTok profile/search API. Therefore this project does not pretend it can
provide profile discovery through pyktok.

### Scrapling
Scrapling is included as an optional open-source HTTP/browser/parser layer.
Use it for public pages where it is appropriate; do not assume it can bypass
platform restrictions.

## Why provider adapters are isolated

TikTok and Instagram do not provide a stable, universal public scraping API.
Third-party packages change independently. The internal model and database
therefore remain stable while provider adapters can be upgraded separately.

## HasData compatibility

HasData exports should be converted into the normalized bundle format above.
A future `hasdata_adapter.py` can automate this conversion without changing
qualification or review logic.

## Scaling plan

1. Keep HasData disabled and run the open-source route.
2. Validate a small batch and manually review A/B/C/D outcomes.
3. Tune `config.py` if needed.
4. Run `python main.py --batch` to resume discovery/collection/qualification toward the 500-email target.
5. Re-run qualification from stored raw data after rule changes.
6. Activate HasData later only through a separate adapter/source switch; do not mix provider-specific logic into qualification.

## Tests

The test suite should cover email normalization, filters, duplicate checks and
qualification rules before scaling.


## Production batch target

The production target is **up to 500 creator leads per run**, with a hard minimum of **2,000 followers**. The final review export requires a public email by default. The discovery pool should be substantially larger (default target: 2,500 candidates) so filtering, duplicates, missing emails, businesses, and weak content do not prevent reaching 500 usable leads.

Final flow: discovery → follower filter → Nigeria/creator filter → content qualification → public email extraction → deduplication → top 500 review queue. HasData remains preserved but is not used by the open-source route.


## Open-source provider adapters (v8)

Provider selection is automatic and recorded in each bundle:
- Instagram: Instaloader -> Scrapling -> requests/BeautifulSoup
- TikTok: TikTokApi -> Scrapling -> requests/BeautifulSoup
- pyktok is retained as an optional dependency but is diagnostic-only; it is not treated as a profile/search API.
- HasData is a separate future source and remains disabled.

Run `python main.py --provider-health` to inspect which optional collectors are installed. This command performs no scraping.

The collector layer never invents follower counts or emails. If a provider fails, the next available provider is attempted and the failure is recorded in `provider.attempt_errors`.


## Deployment-ready live pilot (v10)

HasData is **disabled by default** (`ENABLE_HASDATA = False`). It is not called by the open-source route.

On an internet-connected Linux/macOS machine:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py --preflight
python main.py --provider-health
python main.py --live-test
```

The pilot is resumable and aims for **50 qualified creators with public emails** using a discovery pool of 250. Existing SQLite records and provider bundles are reused, so restarting the command does not require recollecting cached profiles.

One-command equivalent:

```bash
./scripts/run_live_test.sh
```

After the pilot has been manually reviewed, production can be started with:

```bash
./scripts/run_production.sh
```

Production target: 500 qualified public-email creators from a discovery pool of 2,500, with a hard 2,000-follower minimum.

### Important runtime limitation

The current ChatGPT sandbox has no usable outbound DNS/network access, so live Instagram/TikTok collection cannot be truthfully completed here. The commands above are designed for an internet-connected machine.
