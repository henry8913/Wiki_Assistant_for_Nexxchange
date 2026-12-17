"""Poller standalone: controlla Confluence e lancia la formazione.

Viene avviato dall'entrypoint in parallelo al bot (`python -m wiki_assistant.poller`).
È un processo separato di proposito: così non dipende dal ciclo di vita del web
server e non può essere bloccato da un deploy del bot.

Il controllo è **randomico**: dopo ogni verifica il successivo è programmato tra
POLL_MIN_MINUTES e POLL_MAX_MINUTES (max 30). Se non c'è niente di nuovo non
viene registrata nessuna release e la UI non mostra nulla.
"""

import random
import subprocess
import sys
import time

from wiki_assistant.config import (
    POLL_INTERVAL_SECONDS,
    POLL_LOOKBACK_HOURS,
    POLL_MAX_MINUTES,
    POLL_MIN_MINUTES,
    WIKI_API_TOKEN,
    WIKI_EMAIL,
)
from wiki_assistant.ingest_lock import is_locked
from wiki_assistant.poller_checks import (
    last_run_ts,
    next_run_ts,
    recent_changes_count,
    save_last_run,
    save_next_run,
)


def _schedule_next() -> int:
    """Pianifica il prossimo controllo a un minuto randomico."""
    minutes = random.randint(min(POLL_MIN_MINUTES, POLL_MAX_MINUTES), max(POLL_MIN_MINUTES, POLL_MAX_MINUTES))
    save_next_run(time.time() + minutes * 60)
    return minutes


def main() -> None:
    if not WIKI_EMAIL or not WIKI_API_TOKEN:
        print("[poller] credenziali Confluence assenti: poller disattivato", flush=True)
        return

    print(
        f"[poller] attivo: formazione completa randomica ogni {POLL_MIN_MINUTES}-"
        f"{POLL_MAX_MINUTES} minuti (Confluence, siti, portfolio, PDF)",
        flush=True,
    )

    if last_run_ts() == 0:
        save_last_run(time.time())
    if next_run_ts() == 0:
        _schedule_next()

    while True:
        time.sleep(POLL_INTERVAL_SECONDS)

        if time.time() < next_run_ts():
            continue

        # Il lock vero lo prende run_ingest (e lo rilascia a fine corsa):
        # qui controlliamo solo che non ci sia già una formazione in corso.
        if is_locked():
            print("[poller] formazione già in corso, salto", flush=True)
            _schedule_next()
            continue

        # Formazione SEMPRE completa a ogni controllo randomico: anche se
        # Confluence non segnala nulla, può essere cambiato altro (sito,
        # portfolio, PDF) e così nulla resta indietro.
        print("[poller] avvio formazione completa (controllo randomico)", flush=True)
        started = time.time()
        try:
            result = subprocess.run(
                [sys.executable, "-m", "wiki_assistant.ingest.run_ingest"],
                cwd="/app",
            )
            print(
                f"[poller] formazione terminata in {time.time() - started:.0f}s "
                f"(exit {result.returncode})",
                flush=True,
            )
        except Exception as exc:
            print(f"[poller] formazione fallita: {exc}", flush=True)

        minutes = _schedule_next()
        print(f"[poller] prossimo controllo tra {minutes} min", flush=True)


if __name__ == "__main__":
    main()
