import argparse
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from bs4 import BeautifulSoup

from wiki_assistant.config import PUBLIC_BASE_URL
from wiki_assistant.ingest.confluence import ConfluenceCrawler, WikiPage
from wiki_assistant.ingest.image_descriptor import describe_image
from wiki_assistant.ingest.image_handler import download_page_images
from wiki_assistant.ingest.local_docs import ingest_local_pdfs
from wiki_assistant.ingest.prune import prune_orphan_pages
from wiki_assistant.ingest.run_ingest_website import ingest_website
from wiki_assistant.knowledge import get_wiki_knowledge

IMAGES_DIR = Path("data/images")
MAX_VISION_WORKERS = 8
# Le immagini vengono allegate al chunk della pagina (URL + descrizione): sono
# poche e servono a mostrarle insieme alla risposta.
MAX_IMAGES_PER_PAGE = 3


def _served_image_url(image_path: Path) -> str:
    """Public URL of a downloaded wiki image (served by the /wiki-images mount)."""
    try:
        relative = image_path.relative_to(IMAGES_DIR)
    except ValueError:
        return ""
    return f"{PUBLIC_BASE_URL.rstrip('/')}/wiki-images/" + relative.as_posix()


def _describe_safe(image_path: Path) -> str:
    """Describe an image, returning an empty string on failure."""
    try:
        return describe_image(image_path)
    except Exception as exc:
        print(f"  (image error {image_path}: {exc})")
        return ""


def _page_to_text(page: WikiPage) -> str:
    soup = BeautifulSoup(page.content_html, "lxml")
    text = soup.get_text(separator="\n", strip=True)
    return text


def _build_anchor_url(page: WikiPage, heading_id: str) -> str:
    return f"{page.source_url}#{heading_id}"


def _chunk_and_insert(page: WikiPage, text: str, images: list[dict] | None = None):
    kb = get_wiki_knowledge()
    metadata = {
        "source_url": page.source_url,
        "page_id": page.id,
        "space_key": page.space_key,
        "title": page.title,
        "version": page.version,
    }
    if images:
        metadata["images"] = images

    kb.insert(
        name=page.title,
        text_content=text,
        metadata=metadata,
        skip_if_exists=True,
    )


def _stored_version(kb, page_id: str):
    """Return the version of a page already stored in the vector DB, if any."""
    from sqlalchemy import select

    table = kb.vector_db.table
    try:
        with kb.vector_db.Session() as sess:
            rows = sess.execute(
                select(table.c.meta_data)
                .where(table.c.meta_data.contains({"page_id": page_id}))
                .limit(1)
            ).fetchall()
        if rows:
            return (rows[0][0] or {}).get("version")
    except Exception as exc:
        print(f"  (version check error: {exc})")
    return None


def _delete_page_vectors(kb, page_id: str):
    """Remove all vectors tied to a page before re-inserting an updated version."""
    try:
        kb.vector_db.delete_by_metadata({"page_id": page_id})
    except Exception as exc:
        print(f"  (delete error: {exc})")


def ingest_all(
    pages_by_space: dict[str, list[WikiPage]],
    force: bool = False,
    with_images: bool = True,
    crawler=None,
):
    total = sum(len(pages) for pages in pages_by_space.values())
    processed = 0
    updated = 0
    skipped = 0
    added_items: list[dict] = []
    updated_items: list[dict] = []

    for space_key, pages in pages_by_space.items():
        print(f"\nIngesting space: {space_key} ({len(pages)} pages)")

        for page in pages:
            processed += 1
            print(f"  [{processed}/{total}] {page.title}... ", end="", flush=True)
            timings: dict[str, float] = {}

            try:
                kb = get_wiki_knowledge()
                t0 = time.time()
                stored_version = _stored_version(kb, page.id)
                timings["check"] = time.time() - t0

                page_changed = force
                if not force and stored_version is not None:
                    try:
                        if int(stored_version) >= int(page.version):
                            print("up to date")
                            skipped += 1
                            continue
                        page_changed = True
                    except (TypeError, ValueError):
                        page_changed = True

                if page_changed and stored_version is not None:
                    t0 = time.time()
                    _delete_page_vectors(kb, page.id)
                    timings["delete"] = time.time() - t0

                t0 = time.time()
                text = _page_to_text(page)
                timings["text"] = time.time() - t0
                if not text.strip():
                    print("skipped (empty)")
                    continue

                # Raccolgo le immagini piu' grandi della pagina e le descrivo:
                # finiscono nei metadati del chunk, non come chunk separati.
                images_meta: list[dict] = []
                if with_images and page.image_urls and crawler is not None:
                    t0 = time.time()
                    image_paths = download_page_images(crawler, page, IMAGES_DIR)
                    timings["img_download"] = time.time() - t0

                    image_paths.sort(key=lambda item: item[0].stat().st_size, reverse=True)
                    image_paths = image_paths[:MAX_IMAGES_PER_PAGE]

                    if image_paths:
                        t0 = time.time()
                        with ThreadPoolExecutor(max_workers=MAX_VISION_WORKERS) as pool:
                            descriptions = list(
                                pool.map(lambda item: _describe_safe(item[0]), image_paths)
                            )
                        timings["vision"] = time.time() - t0

                        for (img_path, _original_url), description in zip(image_paths, descriptions):
                            if not description:
                                continue
                            images_meta.append(
                                {
                                    "url": _served_image_url(img_path),
                                    "description": description[:180].strip(),
                                }
                            )

                t0 = time.time()
                _chunk_and_insert(page, text, images=images_meta)
                timings["insert"] = time.time() - t0

                updated += 1
                item = {
                    "title": page.title,
                    "space": page.space_key,
                    "url": page.source_url,
                }
                # Solo modifiche reali: una ri-indicizzazione forzata di una
                # pagina invariata non e' una novita'.
                if stored_version is None:
                    added_items.append(item)
                elif str(stored_version) != str(page.version):
                    updated_items.append(item)
                print("ok" + (" (updated)" if stored_version is not None else ""))
                slow = {k: round(v, 1) for k, v in timings.items() if v > 1}
                if slow:
                    print(f"      tempi: {slow}")
            except Exception as e:
                print(f"error: {e}")

    print(
        f"\nIngestion complete. {processed} pages processed "
        f"({updated} inserted/updated, {skipped} unchanged)."
    )
    return {"added": added_items, "updated": updated_items}


def _mark_done() -> None:
    """Segna l'ora dell'ultima formazione completata.

    - `.last_ingest_done` la legge la UI per mostrare "Wiki aggiornato"
    - `.last_ingest` è il cooldown del poller: dopo una formazione (anche
      manuale) non ne parte un'altra per almeno 30 minuti
    """
    import time as _time

    from wiki_assistant.ingest_lock import LOCK_FILE

    now = _time.time()
    for name in (".last_ingest_done", ".last_ingest"):
        try:
            (LOCK_FILE.parent / name).write_text(str(now))
        except Exception:
            pass


def clear_knowledge_base() -> None:
    """Empty the knowledge base: vectors and content metadata.

    Sessions and chat history are untouched. The next ingestion rebuilds
    everything from scratch, so documents deleted from the wiki do not leave
    stale chunks behind.
    """
    from sqlalchemy import create_engine, text

    from wiki_assistant.config import DATABASE_URL
    from wiki_assistant.embeddings import VECTOR_TABLE

    engine = create_engine(DATABASE_URL)

    def qualified(conn, table: str) -> str | None:
        schema = conn.execute(
            text(
                "SELECT table_schema FROM information_schema.tables "
                "WHERE table_name = :t LIMIT 1"
            ),
            {"t": table},
        ).scalar()
        return f'"{schema}"."{table}"' if schema else None

    try:
        with engine.connect() as conn:
            vectors = qualified(conn, VECTOR_TABLE)
            if vectors:
                deleted = conn.execute(text(f"DELETE FROM {vectors}")).rowcount
                print(f"🗑️  Knowledge base svuotata ({deleted} chunk rimossi).")

            contents = qualified(conn, "wiki_knowledge_contents")
            if contents:
                conn.execute(text(f"DELETE FROM {contents}"))

            conn.commit()
    finally:
        engine.dispose()


def _run(args) -> None:
    if args.reset:
        clear_knowledge_base()
        args.force = True

    if args.spaces:
        spaces = [s.strip() for s in args.spaces.split(",") if s.strip()]
    else:
        spaces = None

    crawler = ConfluenceCrawler(spaces=spaces)
    page_changes = {"added": [], "updated": []}
    removed_items: list[dict] = []
    try:
        pages_by_space = crawler.get_all_pages_for_all_spaces()
        page_changes = ingest_all(
            pages_by_space,
            force=args.force,
            with_images=not args.no_images,
            crawler=crawler,
        ) or page_changes

        # Clean up chunks of pages that no longer exist. Only on a full crawl:
        # a partial run (--spaces) must not delete the other spaces.
        if not args.spaces:
            total_pages = sum(len(p) for p in pages_by_space.values())
            if total_pages:
                removed_items = prune_orphan_pages(
                    valid_page_ids={
                        page.id for pages in pages_by_space.values() for page in pages
                    },
                    crawled_spaces=set(pages_by_space),
                    failed_spaces=crawler.failed_spaces,
                )
                if removed_items:
                    print(f"🧹 Rimosse {len(removed_items)} pagine non più nel wiki.")
            else:
                print("⚠️  Nessuna pagina trovata: salto la pulizia.")
    finally:
        crawler.close()

    # Local PDFs in wiki_update/ are always included in a full run.
    pdf_changes = ingest_local_pdfs(force=args.force) or []

    # The company website is included too, unless this is a partial space run
    # or explicitly skipped.
    website_changes = 0
    if not args.spaces and not args.no_website:
        try:
            website_changes = ingest_website(force=args.force) or 0
        except Exception as exc:
            print(f"⚠️  Website ingest saltato: {exc}")

    # Note di rilascio: cosa è cambiato in questa formazione
    from wiki_assistant.changelog import record_release

    # I PDF caricati a mano NON compaiono nelle note di rilascio (restano
    # comunque nella knowledge base).
    release = record_release(
        added=page_changes.get("added"),
        updated=page_changes.get("updated"),
        removed=removed_items,
        pdfs=None,
        website=website_changes,
    )
    if release:
        total = (
            len(release["added"])
            + len(release["updated"])
            + len(release["removed"])
            + len(release["pdfs"])
        )
        print(f"📝 Release registrata: {total} modifiche.")
        # Notifica automatica nel canale Slack (se configurato)
        try:
            from wiki_assistant.slack_news import notify_release

            if notify_release(release):
                print("📣 Notifica inviata su Slack.")
        except Exception as exc:
            print(f"⚠️  Notifica Slack saltata: {exc}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Ingest Confluence wiki into knowledge base")
    parser.add_argument("--spaces", type=str, help="Comma-separated space keys (overrides env)")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-embed every page even if its version is unchanged",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help=(
            "Svuota la knowledge base e ricostruisce tutto da zero "
            "(rimuove anche i chunk di documenti che non esistono piu')"
        ),
    )
    parser.add_argument(
        "--no-website",
        action="store_true",
        help="Skip the Nexxchange website crawl (only Confluence + local PDFs)",
    )
    parser.add_argument(
        "--no-images",
        action="store_true",
        help="Non descrivere le immagini del wiki (piu' veloce, risposte senza immagini)",
    )
    args = parser.parse_args()

    from wiki_assistant.ingest_lock import acquire, release

    if not acquire():
        print("⚠️  Un'altra formazione è in corso (poller o webhook). Riprova tra qualche minuto.")
        raise SystemExit(1)

    try:
        _run(args)
        _mark_done()
    finally:
        release()

