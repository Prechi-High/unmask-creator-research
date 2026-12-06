from __future__ import annotations

import importlib.util
import socket
import sys
from pathlib import Path

from config import BASE_DIR, ENABLE_HASDATA

OPTIONAL = {
    "instaloader": "instagram collector",
    "scrapling": "HTML fallback",
    "TikTokApi": "tiktok collector",
    "pyktok": "tiktok media helper",
    "playwright": "TikTokApi browser runtime",
    "requests": "HTTP client",
    "bs4": "HTML parser",
}

def _importable(name: str) -> bool:
    return importlib.util.find_spec(name) is not None

def _network(host: str) -> dict:
    try:
        ip = socket.gethostbyname(host)
        return {"ok": True, "host": host, "ip": ip}
    except Exception as exc:
        return {"ok": False, "host": host, "error": f"{type(exc).__name__}: {exc}"}

def run_preflight() -> dict:
    root = Path(BASE_DIR)
    return {
        "python": sys.version.split()[0],
        "project_root": str(root),
        "hasdata_enabled": bool(ENABLE_HASDATA),
        "folders": {name: (root / name).exists() for name in ("data", "inputs", "logs")},
        "packages": {name: {"installed": _importable(name), "purpose": purpose} for name, purpose in OPTIONAL.items()},
        "network": {host: _network(host) for host in ("www.google.com", "www.instagram.com", "www.tiktok.com")},
        "next_step": "python main.py --live-test" if all(_network(h)["ok"] for h in ("www.google.com", "www.instagram.com", "www.tiktok.com")) else "Run this project on an internet-connected machine, then use: python main.py --live-test",
    }
