
from pathlib import Path
import json

import src.providers as providers

def test_provider_health_keeps_hasdata_off():
    h = providers.provider_health()
    assert h["hasdata_enabled"] is False
    assert "instaloader" in h["providers"]["instagram"]
    assert "tiktok_api" in h["providers"]["tiktok"]

def test_instagram_falls_back_when_instaloader_fails(tmp_path, monkeypatch):
    monkeypatch.setattr(providers, "_instaloader_collect", lambda handle: (_ for _ in ()).throw(RuntimeError("no session")))
    html = """<html><head><title>Test Creator</title>
    <meta property="og:description" content="Nigerian skincare creator Lagos test@example.com"></head></html>"""
    monkeypatch.setattr(providers, "_fetch_html", lambda url: (html, {}, 200, "scrapling"))
    path = providers.collect_instagram("testcreator", tmp_path/"raw", tmp_path/"bundles", delay=0)
    payload = json.loads(path.read_text())
    assert payload["provider"]["source"] == "scrapling"
    assert "test@example.com" in payload["profile"]["emails_found"]
    assert "instaloader:RuntimeError:no session" in payload["provider"]["attempt_errors"][0]

def test_tiktok_falls_back_when_api_fails(tmp_path, monkeypatch):
    async def fail_api():
        raise RuntimeError("api unavailable")
    monkeypatch.setattr(providers, "_tiktok_api_collect_async", lambda handle: fail_api())
    html = """<html><head><title>Test TikTok</title>
    <script type="application/json">{"userInfo":{"user":{"uniqueId":"creator","nickname":"Creator","signature":"Nigerian skincare","followerCount":2500}}}</script>
    </head></html>"""
    monkeypatch.setattr(providers, "_fetch_html", lambda url: (html, {}, 200, "scrapling"))
    path = providers.collect_tiktok("creator", tmp_path/"raw", tmp_path/"bundles", delay=0)
    payload = json.loads(path.read_text())
    assert payload["provider"]["source"] == "scrapling"
    assert payload["profile"]["followers"] == 2500
    assert payload["provider"]["attempt_errors"][0].startswith("tiktok_api:RuntimeError")
