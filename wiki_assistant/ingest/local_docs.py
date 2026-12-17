import hashlib
from pathlib import Path

from agno.knowledge.chunking.document import DocumentChunking
from agno.knowledge.reader.pdf_reader import PDFReader

from wiki_assistant.knowledge import get_wiki_knowledge
from wiki_assistant.ingest.prune import prune_orphan_pdfs

DEFAULT_DIR = Path("wiki_update")

# Small chunks give sharper embeddings: a whole PDF page is a mix of topics and
# its vector ends up matching nothing in particular.
PDF_CHUNK_SIZE = 1500
PDF_CHUNK_OVERLAP = 200


def _file_hash(path: Path) -> str:
    """Short SHA-256 fingerprint of a file, used to detect updates."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()[:16]


def _stored_hash(kb, source_file: str):
    """Return the fingerprint already stored for a local file, if any."""
    from sqlalchemy import select

    table = kb.vector_db.table
    try:
        with kb.vector_db.Session() as sess:
            rows = sess.execute(
                select(table.c.meta_data)
                .where(table.c.meta_data.contains({"source_file": source_file}))
                .limit(1)
            ).fetchall()
        if rows:
            return (rows[0][0] or {}).get("file_hash")
    except Exception as exc:
        print(f"  (version check error: {exc})")
    return None


def local_pdfs_changed(directory: Path = DEFAULT_DIR) -> bool:
    """True se un PDF locale è nuovo/modificato/rimosso rispetto alla KB."""
    import json

    from sqlalchemy import create_engine, text

    from wiki_assistant.config import DATABASE_URL

    directory = Path(directory)
    if not directory.exists():
        return False
    pdfs = sorted(directory.glob("*.pdf"))
    current = {p.name: _file_hash(p) for p in pdfs}
    try:
        engine = create_engine(DATABASE_URL)
        try:
            with engine.connect() as conn:
                schema = conn.execute(
                    text(
                        "SELECT table_schema FROM information_schema.tables "
                        "WHERE table_name = 'wiki_knowledge_vectors' "
                        "ORDER BY CASE WHEN table_schema = 'ai' THEN 0 ELSE 1 END LIMIT 1"
                    )
                ).scalar()
                table = f'"{schema}"."wiki_knowledge_vectors"' if schema else "wiki_knowledge_vectors"
                rows = conn.execute(
                    text(
                        f"SELECT meta_data->>'source_file', meta_data->>'file_hash' FROM {table} "
                        "WHERE meta_data @> CAST(:m AS jsonb)"
                    ),
                    {"m": json.dumps({"type": "local_pdf"})},
                ).fetchall()
        finally:
            engine.dispose()
        stored = {r[0]: r[1] for r in rows if r[0]}
        if set(stored) != set(current):
            return True
        return any(stored.get(name) != h for name, h in current.items())
    except Exception as exc:
        print(f"  ⚠ controllo PDF locali: {exc}", flush=True)
        return False


def ingest_local_pdfs(directory: Path = DEFAULT_DIR, force: bool = False) -> list[str]:
    """Ingest every PDF in ``directory`` into the knowledge base.

    Files are tracked by name + content fingerprint, so:
    - new PDFs are inserted
    - changed PDFs replace their old chunks
    - unchanged PDFs are skipped (no wasted embeddings)
    """
    directory = Path(directory)
    if not directory.exists():
        print(f"\n📂 Cartella '{directory}' non trovata — salto i PDF locali.")
        return []

    pdfs = sorted(directory.glob("*.pdf"))
    print(f"\n=== PDF locali ({len(pdfs)} file in '{directory}') ===")

    # PDFs deleted from the folder must disappear from the knowledge base too.
    prune_orphan_pdfs({p.name for p in pdfs})

    if not pdfs:
        print(f"📂 Nessun PDF in '{directory}'.")
        return []

    kb = get_wiki_knowledge()
    inserted = 0
    skipped = 0
    changed: list[str] = []

    for pdf in pdfs:
        source_file = pdf.name
        file_hash = _file_hash(pdf)
        stored = _stored_hash(kb, source_file)

        if not force and stored == file_hash:
            print(f"  ✓ {source_file} — già aggiornato")
            skipped += 1
            continue

        try:
            kb.vector_db.delete_by_metadata({"source_file": source_file})
        except Exception as exc:
            print(f"  (delete error {source_file}: {exc})")

        print(f"  ⬆ {source_file} — ingestion...", end=" ", flush=True)
        try:
            kb.insert(
                name=pdf.stem,
                path=str(pdf),
                metadata={
                    "source_url": f"wiki_update/{source_file}",
                    "source_file": source_file,
                    "type": "local_pdf",
                    "file_hash": file_hash,
                    "title": pdf.stem,
                },
                reader=PDFReader(
                    chunking_strategy=DocumentChunking(
                        chunk_size=PDF_CHUNK_SIZE,
                        overlap=PDF_CHUNK_OVERLAP,
                    )
                ),
                skip_if_exists=True,
            )
            inserted += 1
            if stored != file_hash:
                changed.append(source_file)
            print("ok")
        except Exception as exc:
            print(f"errore: {exc}")

    print(f"PDF locali: {inserted} aggiornati/inseriti, {skipped} invariati.")
    return changed
