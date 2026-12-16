"""Registro delle modifiche alla knowledge base ("Note di rilascio").

Ogni formazione scrive qui cosa è stato aggiunto, aggiornato e rimosso. La UI
lo mostra all'utente: così sa cosa è cambiato, anche se non apriva la chat da
un po'.
"""

import json
import time
from pathlib import Path

RELEASES_FILE = Path("data/releases.json")
MAX_RELEASES = 120


def _load() -> list[dict]:
    try:
        return json.loads(RELEASES_FILE.read_text(encoding="utf-8"))
    except Exception:
        return []


def _save(records: list[dict]) -> None:
    try:
        RELEASES_FILE.parent.mkdir(parents=True, exist_ok=True)
        RELEASES_FILE.write_text(
            json.dumps(records, ensure_ascii=False), encoding="utf-8"
        )
    except Exception:
        pass


def record_release(
    added: list[dict] | None = None,
    updated: list[dict] | None = None,
    removed: list[dict] | None = None,
    pdfs: list[str] | None = None,
    website: int = 0,
) -> dict | None:
    """Salva una release. Ritorna None se non è cambiato niente."""
    entry = {
        "ts": time.time(),
        "date": time.strftime("%Y-%m-%d", time.localtime()),
        "added": added or [],
        "updated": updated or [],
        "removed": removed or [],
        "pdfs": pdfs or [],
        "website": website or 0,
    }

    if not any(
        (entry["added"], entry["updated"], entry["removed"], entry["pdfs"], entry["website"])
    ):
        return None

    records = _load()
    records.insert(0, entry)
    _save(records[:MAX_RELEASES])
    return entry


def recent_releases(limit: int = 20) -> list[dict]:
    return _load()[:limit]
