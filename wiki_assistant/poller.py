"""Poller standalone: controlla Confluence e lancia la formazione.

Viene avviato dall'entrypoint in parallelo al bot (`python -m wiki_assistant.poller`).
È un processo separato di proposito: così non dipende dal ciclo di vita del web
server e non può essere bloccato da un deploy del bot.

Le credenziali sono le stesse del `.env` (email + API token Confluence): non
serve configurare nulla in Confluence e nessun cron esterno.
"""

import subprocess
import sys
import time

from wiki_assistant.ingest_lock import acquire, release
from wiki_assistant.poller_checks import recent_changes_count
from wiki_assistant.config import (
    MIN_RUN_INTERVAL_SECONDS,
    POLL_INTERVAL_SECONDS,
    POLL_LOOKBACK_HOURS,
    WIKI_API_TOKEN,
    WIKI_EMAIL,
)
from wiki_assistant.poller_checks import last_run_ts, save_last_run


def main() -> None:
    if not WIKI_EMAIL or not WIKI_API_TOKEN:
        print("[poller] credenziali Confluence assenti: poller disattivato", flush=True)
        return

    print(
        f"[poller] attivo: controllo ogni {POLL_INTERVAL_SECONDS // 60} min, "
        f"finestra {POLL_LOOKBACK_HOURS}h, minimo {MIN_RUN_INTERVAL_SECONDS // 60} min "
        f"tra due formazioni",
        flush=True,
    )

    # Al primo avvio non partire subito (evita una formazione a raffica dopo
    # un riavvio).
    if last_run_ts() == 0:
        save_last_run(time.time())

    while True:
        time.sleep(POLL_INTERVAL_SECONDS)

        if time.time() - last_run_ts() < MIN_RUN_INTERVAL_SECONDS:
            continue

        try:
            changed = recent_changes_count()
        except Exception as exc:
            print(f"[poller] errore nel controllo: {exc}", flush=True)
            continue

        if not changed:
            continue

        if not acquire():
            print("[poller] formazione già in corso, salto", flush=True)
            continue

        print(f"[poller] {changed} pagine modificate di recente: avvio formazione", flush=True)
        save_last_run(time.time())
        started = time.time()
        try:
            subprocess.run(
                [sys.executable, "-m", "wiki_assistant.ingest.run_ingest"],
                cwd="/app",
            )
            print(f"[poller] formazione terminata in {time.time() - started:.0f}s", flush=True)
        except Exception as exc:
            print(f"[poller] formazione fallita: {exc}", flush=True)
        finally:
            release()


if __name__ == "__main__":
    main()
