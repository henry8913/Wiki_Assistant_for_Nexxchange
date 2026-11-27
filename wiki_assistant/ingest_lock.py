"""Lock condiviso per evitare due formazioni in contemporanea.

Il webhook (dentro il bot) e il poller (processo separato) potrebbero far
partire due ingestion insieme: il lock su file, in `data/`, li mette in fila.
"""

import time
from pathlib import Path

LOCK_FILE = Path("data/.ingest.lock")

# Un lock più vecchio di due ore è considerato morto (processo ucciso).
STALE_AFTER_SECONDS = 2 * 3600


def is_locked() -> bool:
    try:
        age = time.time() - LOCK_FILE.stat().st_mtime
    except FileNotFoundError:
        return False
    except Exception:
        return False

    if age > STALE_AFTER_SECONDS:
        release()
        return False
    return True


def acquire() -> bool:
    """Take the lock, or return False when an ingestion is already running."""
    if is_locked():
        return False
    try:
        LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
        LOCK_FILE.write_text(str(time.time()))
        return True
    except Exception:
        return False


def release() -> None:
    try:
        LOCK_FILE.unlink()
    except Exception:
        pass
