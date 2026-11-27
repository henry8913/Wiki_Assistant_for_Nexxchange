"""Pulizia della knowledge base.

Il wiki cambia: le pagine vengono aggiunte, modificate e cancellate; i PDF
spariscono da `wiki_update/`; il sito cambia URL. Senza una pulizia, i chunk
dei documenti rimossi restano nel database e l'assistente finisce per
rispondere con informazioni che non esistono più.

Queste funzioni confrontano ciò che è stato trovato in questa esecuzione con
ciò che è salvato e rimuovono solo gli orfani.
"""

from sqlalchemy import create_engine, text

from wiki_assistant.config import DATABASE_URL
from wiki_assistant.embeddings import VECTOR_TABLE


def _qualified_table(conn) -> str | None:
    schema = conn.execute(
        text(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE table_name = :t LIMIT 1"
        ),
        {"t": VECTOR_TABLE},
    ).scalar()
    return f'"{schema}"."{VECTOR_TABLE}"' if schema else None


def _delete_by_values(conn, table: str, field: str, values: list[str]) -> int:
    if not values:
        return 0
    result = conn.execute(
        text(f"DELETE FROM {table} WHERE meta_data->>'{field}' = ANY(:vals)"),
        {"vals": values},
    )
    return result.rowcount or 0


def prune_orphan_pages(
    valid_page_ids: set[str],
    crawled_spaces: set[str],
    failed_spaces: set[str],
) -> list[dict]:
    """Delete chunks of pages that no longer exist in Confluence.

    Only spaces that were crawled without errors are considered: if a space
    failed (404, timeout), its pages are left untouched.
    """
    safe_spaces = crawled_spaces - failed_spaces
    if not safe_spaces or not valid_page_ids:
        return []

    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            table = _qualified_table(conn)
            if not table:
                return []

            rows = conn.execute(
                text(
                    f"SELECT DISTINCT meta_data->>'page_id' AS pid, "
                    f"meta_data->>'space_key' AS sk, "
                    f"meta_data->>'title' AS title, "
                    f"meta_data->>'source_url' AS url FROM {table} "
                    f"WHERE meta_data->>'page_id' IS NOT NULL"
                )
            ).fetchall()

            orphans = []
            for pid, space, title, url in rows:
                if space in safe_spaces and pid not in valid_page_ids:
                    orphans.append(
                        {"pid": pid, "title": title or "Pagina", "space": space, "url": url or ""}
                    )
            if not orphans:
                return []

            deleted = _delete_by_values(conn, table, "page_id", [o["pid"] for o in orphans])
            conn.commit()
            print(f"🧹 Rimossi {deleted} chunk di {len(orphans)} pagine non più nel wiki.")
            return [{"title": o["title"], "space": o["space"], "url": o["url"]} for o in orphans]
    finally:
        engine.dispose()


def prune_orphan_pdfs(valid_files: set[str]) -> int:
    """Delete chunks of PDFs that are no longer in wiki_update/."""
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            table = _qualified_table(conn)
            if not table:
                return 0

            rows = conn.execute(
                text(
                    f"SELECT DISTINCT meta_data->>'source_file' FROM {table} "
                    f"WHERE meta_data->>'type' = 'local_pdf'"
                )
            ).fetchall()

            orphans = [r[0] for r in rows if r[0] and r[0] not in valid_files]
            if not orphans:
                return 0

            deleted = _delete_by_values(conn, table, "source_file", orphans)
            conn.commit()
            print(f"🧹 Rimossi {deleted} chunk di PDF non più presenti: {orphans}")
            return deleted
    finally:
        engine.dispose()


def prune_orphan_website(valid_urls: set[str]) -> int:
    """Delete website chunks whose page is no longer reachable."""
    if not valid_urls:
        return 0

    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            table = _qualified_table(conn)
            if not table:
                return 0

            rows = conn.execute(
                text(
                    f"SELECT DISTINCT meta_data->>'source_url' FROM {table} "
                    f"WHERE meta_data->>'type' = 'website'"
                )
            ).fetchall()

            orphans = [r[0] for r in rows if r[0] and r[0] not in valid_urls]
            if not orphans:
                return 0

            deleted = _delete_by_values(conn, table, "source_url", orphans)
            conn.commit()
            print(f"🧹 Rimosse {deleted} chunk di pagine web non più presenti.")
            return deleted
    finally:
        engine.dispose()
