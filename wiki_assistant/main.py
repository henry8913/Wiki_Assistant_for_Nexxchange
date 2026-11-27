import base64
import hashlib
import re
import secrets
import time
from html import escape as html_escape
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.cors import CORSMiddleware

from agno.os.app import AgentOS

from wiki_assistant.agent import get_agent
from wiki_assistant.config import ADMIN_USERS, APP_ENV, HOST, PORT, WEBHOOK_SECRET
from wiki_assistant.db import session_db
from wiki_assistant.knowledge import get_wiki_knowledge
from wiki_assistant.webhooks import notify as notify_confluence_event
from wiki_assistant.webhooks import status as webhook_status

agent = get_agent()
agent.db = session_db
agent.add_history_to_context = True
agent.num_history_runs = 5

knowledge = get_wiki_knowledge()

agent_os = AgentOS(
    agents=[agent],
    knowledge=[knowledge],
)

app = agent_os.get_app()


def _admin_credentials() -> dict[str, str]:
    users = {}
    for pair in (ADMIN_USERS or "").split(","):
        if ":" in pair:
            user, _, password = pair.partition(":")
            user, password = user.strip(), password.strip()
            if user and password:
                users[user] = password
    return users


def _admin_authorized(request: Request) -> bool:
    users = _admin_credentials()
    if not users:
        return False
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("basic "):
        return False
    try:
        decoded = base64.b64decode(header.split(" ", 1)[1]).decode("utf-8")
    except Exception:
        return False
    user, _, password = decoded.partition(":")
    expected = users.get(user)
    return bool(expected) and secrets.compare_digest(password, expected)

static_dir = Path(__file__).parent / "static"


class NoCacheStaticFiles(StaticFiles):
    """Serve static files telling the CDN to revalidate.

    Cloudflare caches `.js`/`.css` for hours: without this, a deploy can leave
    users with an old widget.
    """

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response


def _asset_version() -> str:
    """Short hash of the static assets, used to bust the CDN cache."""
    digest = hashlib.sha256()
    for name in ("widget.js", "widget.css"):
        file = static_dir / name
        if file.exists():
            digest.update(file.read_bytes())
    return digest.hexdigest()[:10]


ASSET_VERSION = _asset_version()

if static_dir.exists():
    app.mount("/static", NoCacheStaticFiles(directory=str(static_dir)), name="static")

    @app.api_route("/chat", methods=["GET", "HEAD"], response_class=HTMLResponse)
    async def chat_page(request: Request):
        html = (static_dir / "chat.html").read_text(encoding="utf-8")
        # aggiunge ?v=<hash> così il browser/CDN scarica la versione nuova
        html = re.sub(
            r'(/static/(?:widget\.js|widget\.css))"',
            rf'\1?v={ASSET_VERSION}"',
            html,
        )
        headers = {
            "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
            "Pragma": "no-cache",
            "Expires": "0",
        }
        if request.method == "HEAD":
            return HTMLResponse("", headers=headers)
        return HTMLResponse(html, headers=headers)

    @app.post("/hooks/confluence")
    async def confluence_webhook(request: Request):
        """Confluence ci avvisa quando una pagina cambia: rifacciamo la formazione."""
        token = request.query_params.get("token") or request.headers.get("x-webhook-token", "")

        if not WEBHOOK_SECRET:
            return JSONResponse(
                {"ok": False, "error": "webhook non configurato (WEBHOOK_SECRET vuoto)"},
                status_code=503,
            )
        if token != WEBHOOK_SECRET:
            return JSONResponse({"ok": False, "error": "token non valido"}, status_code=401)

        event_name = ""
        try:
            payload = await request.json()
            event_name = str(payload.get("event") or payload.get("eventType") or "")
        except Exception:
            pass

        notify_confluence_event(event_name)
        return JSONResponse({"ok": True, "queued": True, "event": event_name}, status_code=202)

    @app.post("/api/feedback")
    async def feedback_endpoint(request: Request):
        """👍/👎 su una risposta. Solo raccolta, nessun auto-apprendimento."""
        from wiki_assistant.feedback import add_feedback

        try:
            payload = await request.json()
        except Exception:
            payload = {}

        rating = str(payload.get("rating", "")).lower()
        if rating not in ("up", "down"):
            return JSONResponse({"ok": False, "error": "rating non valido"}, status_code=400)

        try:
            add_feedback(
                rating=rating,
                session_id=str(payload.get("session_id") or ""),
                language=str(payload.get("language") or ""),
                question=str(payload.get("question") or ""),
                answer=str(payload.get("answer") or ""),
                comment=str(payload.get("comment") or ""),
            )
        except Exception as exc:
            print(f"[feedback] errore: {exc}", flush=True)
            return JSONResponse({"ok": False, "error": "salvataggio non riuscito"}, status_code=500)

        return JSONResponse({"ok": True})

    @app.get("/admin", response_class=HTMLResponse)
    async def admin_page(request: Request):
        """Pannello interno: feedback utenti e note di rilascio."""
        from wiki_assistant.feedback import summary

        if not _admin_authorized(request):
            return HTMLResponse(
                "<h1 style='font-family:sans-serif;padding:40px'>401 — credenziali richieste</h1>",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Wiki Assistant Admin"'},
            )

        data = summary(100)
        totals = data.get("totals", {})
        up = totals.get("up", 0)
        down = totals.get("down", 0)

        rows = []
        for item in data.get("latest_negative", []):
            when = time.strftime("%d/%m/%Y %H:%M", time.localtime(item.get("ts") or 0))
            question = html_escape(item.get("question") or "")
            answer = html_escape((item.get("answer") or "")[:300])
            comment = html_escape(item.get("comment") or "")
            lang = html_escape(item.get("language") or "")
            comment_html = f'<div class="comment">💬 {comment}</div>' if comment else ""
            rows.append(
                f'<div class="item">{comment_html}'
                f'<div class="q">{question}</div>'
                f'<div class="meta">{when} · {lang}</div>'
                f'<div class="a">{answer}…</div></div>'
            )

        body = "".join(rows) or '<div class="empty">Nessun feedback negativo. 🎉</div>'

        document = f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Admin · Wiki Assistant</title>
<style>
 body{{margin:0;background:#f3f5f6;font-family:'Open Sans',Helvetica,Arial,sans-serif;color:#243b37}}
 header{{background:#243b37;color:#fff;padding:18px 24px}}
 h1{{margin:0;font-size:20px}}
 .wrap{{max-width:900px;margin:0 auto;padding:20px}}
 .stat{{display:flex;gap:12px;margin-bottom:18px;flex-wrap:wrap}}
 .pill{{background:#fff;border-radius:12px;padding:12px 18px;box-shadow:0 1px 3px rgba(0,0,0,.06);font-size:14px}}
 .pill b{{font-size:20px;display:block}}
 .item{{background:#fff;border-radius:12px;padding:14px 16px;margin-bottom:10px;box-shadow:0 1px 3px rgba(0,0,0,.06);border-left:4px solid #e5484d}}
 .comment{{background:#fff4e5;border:1px solid #ffd7a8;color:#8a5a00;border-radius:8px;padding:8px 10px;font-weight:600;margin-bottom:8px}}
 .q{{font-weight:700;font-size:14.5px;margin-bottom:4px}}
 .meta{{font-size:12px;color:#8a9a95;margin-bottom:6px}}
 .a{{font-size:13px;color:#5c6773;line-height:1.5}}
 .empty{{background:#fff;border-radius:12px;padding:30px;text-align:center;color:#6b7683}}
</style></head><body>
<header><h1>Admin · Wiki Assistant</h1></header>
<div class="wrap">
 <div class="stat">
  <div class="pill">👍 Utili<b>{up}</b></div>
  <div class="pill">👎 Non utili<b>{down}</b></div>
 </div>
 {body}
</div></body></html>"""

        return HTMLResponse(document, headers={"Cache-Control": "no-store"})

    @app.get("/api/feedback")
    async def feedback_report(request: Request, limit: int = 20):
        """Riepilogo feedback (protetto dal token)."""
        from wiki_assistant.feedback import summary

        token = request.query_params.get("token") or request.headers.get("x-webhook-token", "")
        if not WEBHOOK_SECRET or token != WEBHOOK_SECRET:
            return JSONResponse({"ok": False, "error": "token non valido"}, status_code=401)

        return JSONResponse(summary(limit))

    @app.get("/api/version")
    async def app_version():
        """Versione degli asset: la UI la usa per aggiornarsi da sola."""
        return JSONResponse(
            {"version": ASSET_VERSION},
            headers={"Cache-Control": "no-store, max-age=0"},
        )

    @app.get("/api/releases")
    async def releases_page(limit: int = 10):
        """Note di rilascio: cosa è cambiato nelle ultime formazioni."""
        from wiki_assistant.changelog import recent_releases

        return JSONResponse({"releases": recent_releases(limit)})

    @app.get("/hooks/status")
    async def webhook_status_page():
        payload = webhook_status()
        try:
            payload["last_ingest_done"] = float(
                (Path("data") / ".last_ingest_done").read_text().strip()
            )
        except Exception:
            payload["last_ingest_done"] = 0
        return JSONResponse(payload)

img_dir = Path(__file__).parent.parent / "IMG"
if img_dir.exists():
    app.mount("/img", StaticFiles(directory=str(img_dir)), name="img")

# Immagini scaricate dal wiki: servite pubblicamente così le risposte possono
# mostrarle senza che l'utente debba essere loggato su Confluence.
wiki_images_dir = Path("data/images")
if wiki_images_dir.exists():
    app.mount(
        "/wiki-images",
        StaticFiles(directory=str(wiki_images_dir)),
        name="wiki-images",
    )


@app.middleware("http")
async def user_language_middleware(request: Request, call_next):
    """Porta la lingua scelta dall'utente (o del browser) fino all'agente.

    Il widget manda l'header `x-user-language` (es. "fr"); AgentOS lo legge da
    request.state.dependencies e lo inietta nel contesto dell'agente.
    """
    language = (request.headers.get("x-user-language") or "").strip().lower()[:5]
    if language:
        request.state.dependencies = {"language": language}
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if __name__ == "__main__":
    agent_os.serve(
        app="wiki_assistant.main:app",
        host=HOST,
        port=PORT,
        reload=(APP_ENV == "development"),
    )
