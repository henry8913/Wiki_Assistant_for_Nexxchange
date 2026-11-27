"""Aggiornamento automatico della knowledge base.

Confluence può chiamare un webhook quando una pagina viene creata, modificata
o cancellata. Riceviamo l'evento, aspettiamo qualche secondo per raggruppare
le modifiche ravvicinate (chi modifica 5 pagine di fila non deve far partire 5
formazioni) e poi lanciamo l'ingestion una volta sola.
"""

import asyncio
import sys
import time

from wiki_assistant.ingest_lock import acquire, release

# Attesa dopo l'ultimo evento prima di partire.
DEBOUNCE_SECONDS = 90

_state = {
    "pending": False,
    "running": False,
    "last_event": 0.0,
    "last_run_started": 0.0,
    "last_run_finished": 0.0,
    "last_exit_code": None,
    "runs": 0,
    "last_event_name": "",
}

_task: asyncio.Task | None = None


def notify(event_name: str = "") -> None:
    """Register a Confluence event and make sure the worker is running."""
    _state["pending"] = True
    _state["last_event"] = time.time()
    if event_name:
        _state["last_event_name"] = event_name

    global _task
    if _task is None or _task.done():
        _task = asyncio.create_task(_worker())


def status() -> dict:
    return {
        "running": _state["running"],
        "pending": _state["pending"],
        "runs": _state["runs"],
        "last_event_name": _state["last_event_name"],
        "seconds_since_last_event": round(time.time() - _state["last_event"], 1)
        if _state["last_event"]
        else None,
        "seconds_since_last_run": round(time.time() - _state["last_run_finished"], 1)
        if _state["last_run_finished"]
        else None,
        "last_exit_code": _state["last_exit_code"],
    }


async def _worker() -> None:
    while True:
        # aspetta che le modifiche ravvicinate si esauriscano
        while time.time() - _state["last_event"] < DEBOUNCE_SECONDS:
            await asyncio.sleep(5)

        if _state["running"]:
            await asyncio.sleep(10)
            continue

        _state["pending"] = False
        await _run_ingestion()

        if not _state["pending"]:
            return


async def _run_ingestion() -> None:
    if not acquire():
        print("[webhook] formazione già in corso, salto", flush=True)
        return

    _state["running"] = True
    _state["last_run_started"] = time.time()
    started = time.time()
    print("[webhook] avvio formazione automatica...", flush=True)

    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "wiki_assistant.ingest.run_ingest",
            cwd="/app",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        out, _ = await proc.communicate()
        text = (out or b"").decode(errors="replace")

        interesting = [
            line
            for line in text.splitlines()
            if any(
                key in line
                for key in ("Ingestion complete", "PDF locali", "Website:", "🧹", "error:")
            )
        ]
        print(
            f"[webhook] formazione terminata in {time.time() - started:.0f}s "
            f"(exit {proc.returncode})",
            flush=True,
        )
        for line in interesting[-8:]:
            print(f"[webhook] {line}", flush=True)

        _state["last_exit_code"] = proc.returncode
    except Exception as exc:
        print(f"[webhook] formazione fallita: {exc}", flush=True)
        _state["last_exit_code"] = -1
    finally:
        _state["running"] = False
        _state["last_run_finished"] = time.time()
        _state["runs"] += 1
        release()
