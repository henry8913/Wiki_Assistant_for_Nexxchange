"""Funzioni condivise dal poller (controllo modifiche su Confluence)."""

import base64
import time
from pathlib import Path

import httpx

from wiki_assistant.config import (
    POLL_LOOKBACK_HOURS,
    WIKI_API_TOKEN,
    WIKI_BASE_URL,
    WIKI_EMAIL,
)

STATE_FILE = Path("data/.last_ingest")
NEXT_FILE = Path("data/.next_ingest")


def _base_url() -> str:
    base = WIKI_BASE_URL.rstrip("/")
    return base[: -len("/wiki")] if base.endswith("/wiki") else base


def _auth_header() -> dict:
    token = base64.b64encode(f"{WIKI_EMAIL}:{WIKI_API_TOKEN}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def last_run_ts() -> float:
    try:
        return float(STATE_FILE.read_text().strip())
    except Exception:
        return 0.0


def save_last_run(ts: float) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(str(ts))
    except Exception:
        pass


def recent_changes_count(since_ts: float | None = None) -> int:
    """Quante pagine sono cambiate nella finestra di osservazione (1 API call).

    Se since_ts è indicato (es. ultima formazione) conta solo le modifiche
    successive, così non si riattiva per pagine già ingerite.
    """
    floor = time.time() - POLL_LOOKBACK_HOURS * 3600
    if since_ts:
        floor = max(floor, since_ts)
    since = time.strftime("%Y-%m-%d %H:%M", time.gmtime(floor))
    cql = f'type=page and lastmodified > "{since}"'
    with httpx.Client(headers=_auth_header(), timeout=30) as client:
        response = client.get(
            f"{_base_url()}/wiki/rest/api/search",
            params={"cql": cql, "limit": 1},
        )
        response.raise_for_status()
        return int(response.json().get("totalSize") or 0)


def next_run_ts() -> float:
    try:
        return float(NEXT_FILE.read_text().strip())
    except Exception:
        return 0.0


def save_next_run(ts: float) -> None:
    try:
        NEXT_FILE.parent.mkdir(parents=True, exist_ok=True)
        NEXT_FILE.write_text(str(ts))
    except Exception:
        pass
