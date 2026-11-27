"""Feedback degli utenti sulle risposte (👍/👎).

Solo raccolta: nessun apprendimento automatico. I voti servono a noi per
capire dove l'assistente sbaglia e migliorare prompt/knowledge base.
"""

import json
import time
from pathlib import Path

from sqlalchemy import create_engine, text

from wiki_assistant.config import DATABASE_URL

TABLE = "wiki_feedback"


def _table_name(conn) -> str:
    schema = conn.execute(
        text(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE table_schema = 'ai' LIMIT 1"
        )
    ).scalar()
    schema = schema or "public"
    return f'"{schema}"."{TABLE}"'


def ensure_table() -> None:
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _table_name(conn)
            conn.execute(
                text(
                    f"""CREATE TABLE IF NOT EXISTS {name} (
                        id SERIAL PRIMARY KEY,
                        ts DOUBLE PRECISION NOT NULL,
                        rating VARCHAR(8) NOT NULL,
                        session_id VARCHAR(120),
                        language VARCHAR(8),
                        question TEXT,
                        answer TEXT,
                        comment TEXT
                    )"""
                )
            )
            conn.commit()
    finally:
        engine.dispose()


def add_feedback(
    rating: str,
    session_id: str = "",
    language: str = "",
    question: str = "",
    answer: str = "",
    comment: str = "",
) -> None:
    if rating not in ("up", "down"):
        raise ValueError("rating non valido")

    ensure_table()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _table_name(conn)
            conn.execute(
                text(
                    f"INSERT INTO {name} (ts, rating, session_id, language, question, answer, comment) "
                    f"VALUES (:ts, :rating, :session_id, :language, :question, :answer, :comment)"
                ),
                {
                    "ts": time.time(),
                    "rating": rating,
                    "session_id": session_id[:120],
                    "language": language[:8],
                    "question": (question or "")[:2000],
                    "answer": (answer or "")[:4000],
                    "comment": (comment or "")[:1000],
                },
            )
            conn.commit()
    finally:
        engine.dispose()


def summary(limit: int = 20) -> dict:
    ensure_table()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _table_name(conn)
            rows = conn.execute(
                text(
                    f"SELECT rating, count(*) FROM {name} GROUP BY rating"
                )
            ).fetchall()
            counts = {rating: int(total) for rating, total in rows}

            latest = conn.execute(
                text(
                    f"SELECT ts, rating, language, question, left(answer, 400), comment "
                    f"FROM {name} WHERE rating = 'down' ORDER BY ts DESC LIMIT :limit"
                ),
                {"limit": limit},
            ).fetchall()
    finally:
        engine.dispose()

    return {
        "totals": counts,
        "latest_negative": [
            {
                "ts": ts,
                "language": lang,
                "question": question,
                "answer": answer,
                "comment": comment,
            }
            for ts, _rating, lang, question, answer, comment in latest
        ],
    }
