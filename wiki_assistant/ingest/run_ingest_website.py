import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urljoin

import httpx
from bs4 import BeautifulSoup

from wiki_assistant.knowledge import get_wiki_knowledge
from wiki_assistant.ingest.prune import prune_orphan_website

BASE_URL = "https://www.nexxchange.com"
B2B_URL = "https://b2b.nexxchange.com"
HENRYDEV_URL = "https://henrydev.it/"
GITHUB_URL = "https://github.com/henry8913"
LINKEDIN_URL = "https://www.linkedin.com/in/henry-g-full-web-stack-developer/"
# LinkedIn blocca i bot (HTTP 999): il contenuto del profilo pubblico e' stato
# letto dal browser e viene conservato qui come istantanea.
LINKEDIN_TEXT = """Profilo LinkedIn di Henry Grecchi — https://www.linkedin.com/in/henry-g-full-web-stack-developer/
Nome: Henry Grecchi (He/Him)
Titolo: Software Developer | .NET & Full Stack MERN <React • Node.js • MongoDB />
Località: Italia
Sito web: henrydev.it

Esperienza:
- Software Developer | .NET & Full Stack MERN <React • Node.js • MongoDB /> presso Nexxchange, Italia — marzo 2026 - presente (10 mesi)
  Competenze: progettazione software, settore software

Informazioni: sviluppatore software in contesto aziendale internazionale, specializzato in soluzioni applicative Microsoft .NET (C#, SQL Server, API REST) e stack MERN (React, Node.js, Express, MongoDB); oltre dieci anni di esperienza a contatto con il pubblico.

Link: henrydev.it · GitHub henry8913"""


def _linkedin_text() -> str:
    return LINKEDIN_TEXT.strip()
VISITED = set()
MAX_PAGES = 30
MAX_B2B_PAGES = 60
HEADERS = {"User-Agent": "Mozilla/5.0"}


def _extract_text(url: str) -> str | None:
    try:
        resp = httpx.get(url, timeout=15, headers=HEADERS, follow_redirects=True)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")

        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()

        text = soup.get_text(separator="\n", strip=True)
        return text
    except Exception as e:
        print(f"  ⚠ errore: {e}")
        return None


def _crawl(start_url: str, base_domain: str, max_pages: int, visited: set | None = None):
    visited = visited if visited is not None else set()
    to_visit = [start_url]
    pages = []

    while to_visit and len(pages) < max_pages:
        url = to_visit.pop(0)
        if url in visited:
            continue
        visited.add(url)

        print(f"  [{len(pages) + 1}/{max_pages}] {url}... ", end="", flush=True)
        text = _extract_text(url)
        if not text or len(text.strip()) < 100:
            print("skipped")
            continue

        pages.append((url, text))
        print(f"ok ({len(text)} chars)")

        try:
            resp = httpx.get(url, timeout=10, headers=HEADERS, follow_redirects=True)
            soup = BeautifulSoup(resp.text, "lxml")
            for link in soup.find_all("a", href=True):
                href = link["href"]
                full = href if href.startswith("http") else f"{base_domain}{href}" if href.startswith("/") else None
                if full and base_domain in full and full not in visited and "#" not in full:
                    to_visit.append(full)
        except Exception:
            pass

    return pages


def _text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="ignore")).hexdigest()[:16]


def _stored_hash(kb, url: str):
    from sqlalchemy import select

    table = kb.vector_db.table
    try:
        with kb.vector_db.Session() as sess:
            rows = sess.execute(
                select(table.c.meta_data)
                .where(table.c.meta_data.contains({"type": "website", "source_url": url}))
                .limit(1)
            ).fetchall()
        if rows:
            return (rows[0][0] or {}).get("content_hash")
    except Exception:
        pass
    return None


def _vectors_table(conn) -> str:
    from sqlalchemy import text

    schema = conn.execute(
        text(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE table_name = 'wiki_knowledge_vectors' "
            "ORDER BY CASE WHEN table_schema = 'ai' THEN 0 ELSE 1 END LIMIT 1"
        )
    ).scalar()
    return f'"{schema}"."wiki_knowledge_vectors"' if schema else "wiki_knowledge_vectors"


def _stored_hash_light(conn, url: str):
    """Hash già salvato in KB per un URL (senza caricare modelli/embeddings)."""
    from sqlalchemy import text

    table = _vectors_table(conn)
    row = conn.execute(
        text(
            f"SELECT meta_data->>'content_hash' FROM {table} "
            "WHERE meta_data @> CAST(:m AS jsonb) LIMIT 1"
        ),
        {"m": json.dumps({"type": "website", "source_url": url})},
    ).fetchone()
    return row[0] if row else None


def _fetch_page(url: str):
    """ scarica una pagina: ritorna (url, testo, link interni). """
    try:
        resp = httpx.get(url, timeout=15, headers=HEADERS, follow_redirects=True)
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "lxml")
        links = []
        for link in soup.find_all("a", href=True):
            href = link["href"]
            if href.startswith("http"):
                links.append(href)
        for tag in soup(["script", "style", "nav", "footer", "header", "aside"]):
            tag.decompose()
        return url, soup.get_text(separator="\n", strip=True), links
    except Exception:
        return url, None, []


def _crawl_parallel(start_url: str, base_domain: str, max_pages: int):
    """Crawl veloce e silenzioso (per il controllo del poller)."""
    visited = {start_url}
    pages = []
    batch = [start_url]
    with ThreadPoolExecutor(max_workers=8) as pool:
        while batch and len(pages) < max_pages:
            results = list(pool.map(_fetch_page, batch))
            nxt = []
            for url, txt, links in results:
                if txt and len(txt.strip()) >= 100:
                    pages.append((url, txt))
                for full in links:
                    if base_domain not in full or "#" in full:
                        continue
                    if full in visited or full in nxt:
                        continue
                    nxt.append(full)
            batch = nxt[: max_pages - len(pages)]
            visited.update(batch)
            if not batch:
                break
    return pages[:max_pages]


def external_sources_changed() -> bool:
    """True se sito/portfolio/GitHub sono cambiati rispetto alla knowledge base.

    Controllo in sola lettura (non scrive nulla), usato dal poller ogni 8-30 min.
    """
    def collect():
        with ThreadPoolExecutor(max_workers=4) as pool:
            f_www = pool.submit(_crawl_parallel, BASE_URL, BASE_URL, MAX_PAGES)
            f_b2b = pool.submit(_crawl_parallel, B2B_URL, B2B_URL, MAX_B2B_PAGES)
            f_henry = pool.submit(_henrydev_text)
            f_github = pool.submit(_github_text)
            pages = list(f_www.result()) + list(f_b2b.result())
            henry_text = f_henry.result()
            github_text = f_github.result()
        if henry_text:
            pages.append((HENRYDEV_URL, henry_text))
        if github_text:
            pages.append((GITHUB_URL, github_text))
        return pages

    try:
        from sqlalchemy import create_engine

        from wiki_assistant.config import DATABASE_URL

        pages = collect()
        engine = create_engine(DATABASE_URL)
        try:
            with engine.connect() as conn:
                for url, txt in pages:
                    if _stored_hash_light(conn, url) != _text_hash(txt):
                        print(f"  [check] cambiata: {url}", flush=True)
                        return True
        finally:
            engine.dispose()
        return False
    except Exception as exc:
        print(f"  ⚠ controllo siti: {exc}", flush=True)
        return False


def _logical_url(url: str) -> str:
    """La stessa pagina in lingue diverse (?setlang=xx) conta una volta sola."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "setlang"]
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", urlencode(query), ""))


def _page_title(url: str) -> str:
    if url.startswith(HENRYDEV_URL):
        return "Henry Dev — Portfolio di Henry Grecchi"
    if url.startswith(GITHUB_URL):
        return "GitHub — henry8913 (Henry Grecchi)"
    if url.startswith("https://www.linkedin.com/in/henry"):
        return "LinkedIn — Henry Grecchi"
    if url.startswith(B2B_URL):
        path = url.replace(B2B_URL, "").strip("/").replace("/", " — ")
        return f"B2B — {path or 'Home'}"
    return url.replace(BASE_URL, "").strip("/").replace("/", " — ") or "Home"


def _henrydev_text() -> str | None:
    """Testo del portfolio henrydev.it (SPA Vite: i contenuti sono nel bundle JS)."""
    try:
        html = httpx.get(HENRYDEV_URL, timeout=20, headers=HEADERS, follow_redirects=True).text
        soup = BeautifulSoup(html, "lxml")
        parts = []
        if soup.title:
            parts.append(soup.title.get_text(strip=True))
        for meta in soup.find_all("meta"):
            if (meta.get("name") or meta.get("property")) in (
                "description",
                "og:title",
                "og:description",
            ):
                parts.append(meta.get("content") or "")
        seen_lines: list[str] = []
        links: list[str] = []
        for tag in soup.find_all("script", src=True):
            src = tag.get("src") or ""
            if not src.endswith(".js"):
                continue
            js_url = urljoin(HENRYDEV_URL, src)
            js = httpx.get(js_url, timeout=25, headers=HEADERS, follow_redirects=True).text
            match = re.search(r"siteName:`henrydev\.it`", js)
            seg = js[max(0, match.start() - 8): match.start() + 32000] if match else js
            for value in re.findall(r"`([^`]{4,600})`", seg):
                value = value.strip()
                if " " not in value:
                    continue
                if re.search(
                    r"[{};=`]|^\s*[,]|^\s*(var|const|let|function|return|import)\b|[<>]",
                    value,
                ):
                    continue
                if "Cmd/Ctrl" in value:
                    continue
                if value not in seen_lines:
                    seen_lines.append(value)
            for link in re.findall(r"`(https?://[^`\s]+)`", seg):
                if re.search(r"\.(png|jpe?g|gif|svg|webp)(\?|$)", link, re.IGNORECASE):
                    continue
                if "images.unsplash.com" in link or "wa.me/" in link or "${" in link:
                    continue
                if link not in links:
                    links.append(link)
        if not seen_lines:
            return None
        text = "\n".join(parts + seen_lines)
        if links:
            text += "\n\nLink presenti nel sito:\n" + "\n".join(links)
        return text
    except Exception as exc:
        print(f"  ⚠ henrydev.it: {exc}")
        return None


def _strip_markdown(raw: str) -> str:
    raw = re.sub(r"<img[^>]*>", "", raw, flags=re.IGNORECASE)
    raw = re.sub(r"<[^>]+>", " ", raw)
    raw = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", raw)
    raw = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", raw)
    raw = re.sub(r"https?://\S+", " ", raw)
    raw = re.sub(r"\n{3,}", "\n\n", raw)
    return raw.strip()


def _github_text() -> str | None:
    """Profilo GitHub pubblico di henry8913: bio, README profilo e repo."""
    try:
        headers = {"Accept": "application/vnd.github+json", "User-Agent": "WikiAssistant"}
        user_resp = httpx.get(
            "https://api.github.com/users/henry8913", timeout=20, headers=headers
        )
        user = user_resp.json()
        if not isinstance(user, dict) or user_resp.status_code != 200:
            print(f"  ⚠ github api: {user_resp.status_code}")
            return None
        lines = [
            "Profilo GitHub ufficiale di henry8913",
            f"Nome: {user.get('name') or 'Henry G.'}",
            f"Username: {user.get('login')}",
            f"Bio: {user.get('bio') or ''}",
            f"Località: {user.get('location') or ''}",
            f"Sito web: {user.get('blog') or ''}",
            f"Repository pubblici: {user.get('public_repos')}",
            f"Account creato il: {(user.get('created_at') or '')[:10]}",
            f"Profilo: {user.get('html_url')}",
        ]
        # README del profilo (repo henry8913/henry8913)
        for branch in ("main", "master"):
            raw = httpx.get(
                f"https://raw.githubusercontent.com/henry8913/henry8913/{branch}/README.md",
                timeout=20,
                headers=HEADERS,
            )
            if raw.status_code == 200:
                readme = _strip_markdown(raw.text)
                if readme:
                    lines.append("\n--- README del profilo GitHub ---\n" + readme[:6000])
                break
        repos_resp = httpx.get(
            "https://api.github.com/users/henry8913/repos?per_page=100&sort=updated",
            timeout=25,
            headers=headers,
        )
        repos = repos_resp.json()
        if isinstance(repos, list) and repos:
            lines.append("\n--- Repository pubblici ---")
            for repo in repos:
                if not isinstance(repo, dict):
                    continue
                lines.append(
                    f"- {repo.get('name')}: {repo.get('description') or ''} "
                    f"(linguaggio: {repo.get('language') or 'n/d'}, stelle: {repo.get('stargazers_count', 0)}, "
                    f"URL: {repo.get('html_url')})"
                )
        return "\n".join(lines)
    except Exception as exc:
        print(f"  ⚠ github: {exc}")
        return None


def _insert_into_kb(kb, pages: list, force: bool = False) -> list[str]:
    updated: list[str] = []
    for url, text in pages:
        title = _page_title(url)
        content_hash = _text_hash(text)

        if not force and _stored_hash(kb, url) == content_hash:
            print(f"  ✓ {url} — già aggiornato")
            continue

        try:
            kb.vector_db.delete_by_metadata({"type": "website", "source_url": url})
        except Exception:
            pass

        domain = url.split("/")[2] if "://" in url else "nexxchange.com"
        kb.insert(
            name=f"Nexxchange — {title}" if "nexxchange" in domain else title,
            text_content=text,
            metadata={
                "source_url": url,
                "title": title,
                "type": "website",
                "domain": domain,
                "content_hash": content_hash,
            },
            skip_if_exists=True,
        )
        updated.append(url)
    return updated


def ingest_website(force: bool = False) -> int:
    print(f"\n=== Crawl website + portfolio + GitHub ===\n")
    pages: list[tuple[str, str]] = []

    print(f"== Nexxchange website (max {MAX_PAGES} pages) ==")
    pages.extend(_crawl(BASE_URL, BASE_URL, MAX_PAGES))

    print(f"\n== Nexxchange B2B website (max {MAX_B2B_PAGES} pages) ==")
    pages.extend(_crawl(B2B_URL, B2B_URL, MAX_B2B_PAGES))

    print("\n== henrydev.it (portfolio) ==")
    henry_text = _henrydev_text()
    if henry_text:
        print(f"  ok ({len(henry_text)} chars)")
        pages.append((HENRYDEV_URL, henry_text))
    else:
        print("  skipped")

    print("\n== linkedin.com/in/henry-g-full-web-stack-developer ==")
    linkedin_text = _linkedin_text()
    print(f"  ok ({len(linkedin_text)} chars)")
    pages.append((LINKEDIN_URL, linkedin_text))

    print("\n== github.com/henry8913 ==")
    github_text = _github_text()
    if github_text:
        print(f"  ok ({len(github_text)} chars)")
        pages.append((GITHUB_URL, github_text))
    else:
        print("  skipped")

    print(f"\nCrawled {len(pages)} pages, inserting into knowledge base...")
    kb = get_wiki_knowledge()
    updated = _insert_into_kb(kb, pages, force=force)
    # "14 pagine" erano le 14 varianti di lingua della stessa pagina: conto
    # le pagine logiche (senza ?setlang=xx).
    # Tutte le fonti web (www/b2b nexxchange, henrydev.it, GitHub, LinkedIn)
    # si aggiornano in KB "dietro le quinte": l'assistente resta sempre
    # allineato, ma non contano nelle release/notifiche ai canali. Le release
    # nascono solo dalle modifiche del wiki Confluence.
    refreshed = len({_logical_url(u) for u in updated})
    inserted = 0

    # URLs that are no longer crawled must not stay in the knowledge base.
    if pages:
        prune_orphan_website({url for url, _ in pages})

    print(
        f"\n✅ Website: {refreshed} pagine aggiornate/inserite su {len(pages)} "
        "(dietro le quinte, non conteggiate nella release)."
    )
    return inserted


def main():
    ingest_website()


if __name__ == "__main__":
    main()
