"""Conversazioni recenti (per il pannello admin)."""

import time

from sqlalchemy import create_engine, text

from wiki_assistant.config import DATABASE_URL
from wiki_assistant.feedback import _table_name as _feedback_table


def _sessions_table(conn) -> str | None:
    schema = conn.execute(
        text(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE table_name = 'wiki_sessions' LIMIT 1"
        )
    ).scalar()
    return f'"{schema}"."wiki_sessions"' if schema else None


def recent_sessions(limit: int = 30) -> list[dict]:
    """Ultime sessioni con la prima domanda e il numero di scambi."""
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            table = _sessions_table(conn)
            if not table:
                return []
            rows = conn.execute(
                text(
                    f"SELECT session_id, created_at, updated_at, "
                    f"(runs->0->'input'->>'input_content') AS first_question, "
                    f"jsonb_array_length(runs) AS exchanges "
                    f"FROM {table} "
                    f"WHERE jsonb_array_length(runs) > 0 "
                    f"ORDER BY updated_at DESC NULLS LAST LIMIT :limit"
                ),
                {"limit": limit},
            ).fetchall()
    finally:
        engine.dispose()

    out = []
    for session_id, created, updated, question, exchanges in rows:
        ts = updated or created or 0
        out.append(
            {
                "session_id": session_id,
                "ts": ts,
                "when": time.strftime("%d/%m %H:%M", time.localtime(ts)) if ts else "",
                "question": (question or "").strip()[:220],
                "exchanges": int(exchanges or 0),
            }
        )
    return out
