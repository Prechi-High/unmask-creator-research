"""Small HTTP wrapper for the Unmask Creator Research pipeline.

The research engine remains a CLI (main.py). This API is intentionally
read-only/lightweight so the repository can be deployed and health-checked on
Vercel without starting a long-running scraper inside a request.
"""

from fastapi import FastAPI

app = FastAPI(title="Unmask Creator Research", version="1.0.0")


@app.get("/")
def root():
    return {
        "service": "unmask-creator-research",
        "status": "ok",
        "mode": "api-wrapper",
        "hasdata_enabled": False,
        "message": "Research engine is available as the repository CLI; scraping is not started by this endpoint.",
    }


@app.get("/health")
def health():
    return {"status": "ok", "hasdata_enabled": False}
