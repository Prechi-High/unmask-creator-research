"""Optional pyktok enrichment for public TikTok user pages.

pyktok is used only against a public TikTok user URL. It is not used to
circumvent login, CAPTCHA, or access controls. If it cannot run in the
environment, the caller records the error and continues with TikTokApi/HTML.
"""
from __future__ import annotations

import csv
import tempfile
from pathlib import Path
from typing import Any


def collect_user_page(handle: str, limit: int = 30) -> list[dict[str, Any]]:
    import pyktok as pyk

    handle = handle.lstrip("@")
    url = f"https://www.tiktok.com/@{handle}"
    with tempfile.TemporaryDirectory(prefix="unmask_pyktok_") as tmp:
        out = Path(tmp) / "tiktok.csv"
        pyk.save_tiktok_multi_page(
            url,
            save_video=False,
            save_metadata=True,
            metadata_fn=str(out),
        )
        if not out.exists():
            return []

        rows: list[dict[str, Any]] = []
        with out.open("r", encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                rows.append(dict(row))
                if len(rows) >= limit:
                    break
        return rows
