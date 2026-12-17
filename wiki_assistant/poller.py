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
from wiki_assistant.ingest_lock import acquire, release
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

    from wiki_assistant.ingest.local_docs import local_pdfs_changed
    from wiki_assistant.ingest.run_ingest_website import external_sources_changed

    print(
        f"[poller] attivo: prossimo controllo randomico tra {POLL_MIN_MINUTES} e "
        f"{POLL_MAX_MINUTES} minuti (Confluence, siti, portfolio, GitHub, PDF)",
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

        reasons: list[str] = []

        try:
            changed = recent_changes_count(last_run_ts() or None)
            if changed:
                reasons.append(f"{changed} pagine Confluence")
        except Exception as exc:
            print(f"[poller] errore nel controllo Confluence: {exc}", flush=True)

        try:
            if external_sources_changed():
                reasons.append("siti web / portfolio / GitHub")
        except Exception as exc:
            print(f"[poller] errore nel controllo siti: {exc}", flush=True)

        try:
            if local_pdfs_changed():
                reasons.append("PDF locali")
        except Exception as exc:
            print(f"[poller] errore nel controllo PDF locali: {exc}", flush=True)

        if not reasons:
            minutes = _schedule_next()
            print(f"[poller] nessuna modifica, prossimo controllo tra {minutes} min", flush=True)
            continue

        if not acquire():
            print("[poller] formazione già in corso, salto", flush=True)
            _schedule_next()
            continue

        print(f"[poller] modifiche rilevate ({', '.join(reasons)}): avvio formazione", flush=True)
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

        minutes = _schedule_next()
        print(f"[poller] prossimo controllo tra {minutes} min", flush=True)


if __name__ == "__main__":
    main()
