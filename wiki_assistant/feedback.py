"""Feedback degli utenti sulle risposte (👍/👎).

Solo raccolta: nessun apprendimento automatico. I voti servono a noi per
capire dove l'assistente sbaglia e migliorare prompt/knowledge base.
"""

import threading
import time

from sqlalchemy import create_engine, text

from wiki_assistant.config import DATABASE_URL

TABLE = "wiki_feedback"

# La tabella va creata una volta sola per processo: prima ogni richiesta
# apriva una connessione in più solo per controllare che esistesse.
_ENSURED = False
_ENSURE_LOCK = threading.Lock()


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
    global _ENSURED
    if _ENSURED:
        return
    with _ENSURE_LOCK:
        if _ENSURED:
            return
        _ensure_table_once()
        _ENSURED = True


def _ensure_table_once() -> None:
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
            # colonne aggiunte dopo (retrocompatibile)
            for column, ddl in (
                ("status", "VARCHAR(16) DEFAULT 'open'"),
                ("resolved_at", "DOUBLE PRECISION"),
                ("resolved_lang", "VARCHAR(8)"),
                ("resolved_by", "VARCHAR(80)"),
                ("reporter", "VARCHAR(80)"),
                ("club", "VARCHAR(80)"),
            ):
                conn.execute(
                    text(f"ALTER TABLE {name} ADD COLUMN IF NOT EXISTS {column} {ddl}")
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
    reporter: str = "",
    club: str = "",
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
                    f"INSERT INTO {name} (ts, rating, session_id, language, question, answer, comment, reporter, club) "
                    f"VALUES (:ts, :rating, :session_id, :language, :question, :answer, :comment, :reporter, :club)"
                ),
                {
                    "ts": time.time(),
                    "rating": rating,
                    "session_id": session_id[:120],
                    "language": language[:8],
                    "question": (question or "")[:2000],
                    "answer": (answer or "")[:4000],
                    "comment": (comment or "")[:1000],
                    "reporter": (reporter or "")[:80],
                    "club": (club or "")[:80],
                },
            )
            conn.commit()
    finally:
        engine.dispose()


def set_status(feedback_id: int, resolved: bool, language: str = "", user: str = "") -> None:
    ensure_table()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _table_name(conn)
            if resolved:
                conn.execute(
                    text(
                        f"UPDATE {name} SET status = 'resolved', resolved_at = :ts, "
                        f"resolved_lang = :lang, resolved_by = :user WHERE id = :id"
                    ),
                    {
                        "ts": time.time(),
                        "lang": (language or "")[:8],
                        "user": (user or "")[:80],
                        "id": feedback_id,
                    },
                )
            else:
                conn.execute(
                    text(
                        f"UPDATE {name} SET status = 'open', resolved_at = NULL, "
                        f"resolved_lang = NULL, resolved_by = NULL WHERE id = :id"
                    ),
                    {"id": feedback_id},
                )
            conn.commit()
    finally:
        engine.dispose()


def clubs(limit: int = 50) -> list[dict]:
    """Club presenti nei feedback, dal più frequente."""
    ensure_table()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _table_name(conn)
            rows = conn.execute(
                text(
                    f"SELECT club, count(*) FROM {name} "
                    f"WHERE rating = 'down' AND coalesce(club, '') <> '' "
                    f"GROUP BY club ORDER BY count(*) DESC, club ASC LIMIT :limit"
                ),
                {"limit": max(1, min(int(limit or 50), 200))},
            ).fetchall()
    finally:
        engine.dispose()
    return [{"name": c, "count": int(n)} for c, n in rows]


def resolvers() -> list[str]:
    """Chi ha già segnato qualcosa come risolto."""
    ensure_table()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _table_name(conn)
            rows = conn.execute(
                text(
                    f"SELECT DISTINCT resolved_by FROM {name} "
                    f"WHERE coalesce(resolved_by, '') <> '' ORDER BY resolved_by"
                )
            ).fetchall()
    finally:
        engine.dispose()
    return [r[0] for r in rows]


def summary(
    limit: int = 100,
    status: str = "all",
    language: str = "all",
    q: str = "",
    club: str = "all",
    resolver: str = "all",
) -> dict:
    """Riepilogo feedback, con filtri per stato e lingua."""
    ensure_table()
    try:
        limit = max(1, min(int(limit or 100), 500))
    except (TypeError, ValueError):
        limit = 100
    q = (q or "").strip()[:200]
    engine = create_engine(DATABASE_URL)

    where = ["rating = 'down'"]
    params: dict = {"limit": limit}
    if status in ("open", "resolved"):
        if status == "open":
            where.append("(status IS NULL OR status = 'open')")
        else:
            where.append("status = 'resolved'")
    if language and language != "all":
        where.append("language = :language")
        params["language"] = language
    if club and club != "all":
        where.append("club = :club")
        params["club"] = club
    if resolver and resolver != "all":
        if resolver == "__none__":
            where.append("coalesce(resolved_by, '') = ''")
        else:
            where.append("resolved_by = :resolver")
            params["resolver"] = resolver
    if q:
        # % e _ sono wildcard SQL: se l'utente li digita vanno cercati alla lettera
        escaped = q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        where.append(
            "(coalesce(question,'') ILIKE :q ESCAPE '\\' "
            "OR coalesce(comment,'') ILIKE :q ESCAPE '\\' "
            "OR coalesce(answer,'') ILIKE :q ESCAPE '\\' "
            "OR coalesce(reporter,'') ILIKE :q ESCAPE '\\' "
            "OR coalesce(club,'') ILIKE :q ESCAPE '\\')"
        )
        params["q"] = f"%{escaped}%"

    try:
        with engine.connect() as conn:
            name = _table_name(conn)
            rows = conn.execute(
                text(f"SELECT rating, count(*) FROM {name} GROUP BY rating")
            ).fetchall()
            counts = {rating: int(total) for rating, total in rows}

            open_count = conn.execute(
                text(
                    f"SELECT count(*) FROM {name} WHERE rating = 'down' "
                    f"AND (status IS NULL OR status = 'open')"
                )
            ).scalar() or 0
            resolved_count = conn.execute(
                text(
                    f"SELECT count(*) FROM {name} WHERE rating = 'down' AND status = 'resolved'"
                )
            ).scalar() or 0

            latest = conn.execute(
                text(
                    f"SELECT id, ts, language, question, answer, comment, status, "
                    f"resolved_lang, resolved_by, reporter, club "
                    f"FROM {name} WHERE " + " AND ".join(where) +
                    " ORDER BY ts DESC LIMIT :limit"
                ),
                params,
            ).fetchall()
    finally:
        engine.dispose()

    return {
        "totals": counts,
        "open": int(open_count),
        "resolved": int(resolved_count),
        "latest_negative": [
            {
                "id": row_id,
                "ts": ts,
                "language": lang,
                "question": question,
                "answer": answer,
                "comment": comment,
                "status": status_value or "open",
                "resolved_lang": resolved_lang,
                "resolved_by": resolved_by,
                "reporter": reporter,
                "club": club,
            }
            for (
                row_id, ts, lang, question, answer, comment,
                status_value, resolved_lang, resolved_by, reporter, club,
            ) in latest
        ],
    }
