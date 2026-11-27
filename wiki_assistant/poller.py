"""Controllo periodico di Confluence.

Le credenziali sono già nel `.env` (email + API token): il bot può chiedere a
Confluence "ci sono pagine modificate di recente?" e, se sì, lanciare la
formazione. Nessuna configurazione lato Confluence e nessun cron esterno.

Se Confluence ha anche il webhook configurato, gli aggiornamenti arrivano
ancora prima (~2 minuti); questo poller è la rete di sicurezza.
"""

import asyncio
import base64
import time
from pathlib import Path

import httpx

from wiki_assistant.config import (
    MIN_RUN_INTERVAL_SECONDS,
    POLL_INTERVAL_SECONDS,
    POLL_LOOKBACK_HOURS,
    WIKI_API_TOKEN,
    WIKI_BASE_URL,
    WIKI_EMAIL,
)
from wiki_assistant.webhooks import notify, status as webhook_status

STATE_FILE = Path("data/.last_ingest")


def _base_url() -> str:
    base = WIKI_BASE_URL.rstrip("/")
    return base[: -len("/wiki")] if base.endswith("/wiki") else base


def _auth_header() -> dict:
    token = base64.b64encode(f"{WIKI_EMAIL}:{WIKI_API_TOKEN}".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def _last_run_ts() -> float:
    try:
        return float(STATE_FILE.read_text().strip())
    except Exception:
        return 0.0


def _save_last_run(ts: float) -> None:
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(str(ts))
    except Exception:
        pass


def recent_changes_count() -> int:
    """How many pages changed in the lookback window (1 API call)."""
    cql = (
        'type=page and lastmodified > "'
        + time.strftime("%Y-%m-%d %H:%M", time.gmtime(time.time() - POLL_LOOKBACK_HOURS * 3600))
        + '"'
    )
    with httpx.Client(headers=_auth_header(), timeout=30) as client:
        response = client.get(
            f"{_base_url()}/wiki/rest/api/search",
            params={"cql": cql, "limit": 1},
        )
        response.raise_for_status()
        return int(response.json().get("totalSize") or 0)


async def poll_loop() -> None:
    if not WIKI_EMAIL or not WIKI_API_TOKEN:
        print("[poller] credenziali Confluence assenti: poller disattivato", flush=True)
        return

    print(
        f"[poller] attivo: controllo ogni {POLL_INTERVAL_SECONDS // 60} min, "
        f"finestra {POLL_LOOKBACK_HOURS}h, minimo {MIN_RUN_INTERVAL_SECONDS // 60} min tra le formazioni",
        flush=True,
    )

    # Al primo avvio non partire subito: evita una formazione a raffica dopo
    # ogni deploy/riavvio.
    if _last_run_ts() == 0:
        _save_last_run(time.time())

    while True:
        await asyncio.sleep(POLL_INTERVAL_SECONDS)

        # se la formazione è già in corso non serve fare nulla
        if webhook_status().get("running"):
            continue

        elapsed = time.time() - _last_run_ts()
        if elapsed < MIN_RUN_INTERVAL_SECONDS:
            continue

        try:
            changed = await asyncio.to_thread(recent_changes_count)
        except Exception as exc:
            print(f"[poller] errore nel controllo: {exc}", flush=True)
            continue

        if changed:
            print(f"[poller] {changed} pagine modificate di recente: avvio formazione", flush=True)
            _save_last_run(time.time())
            notify("poller")
