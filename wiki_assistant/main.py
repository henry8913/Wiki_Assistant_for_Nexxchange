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
    async def admin_page(request: Request, status: str = "open", lang: str = "all"):
        """Pannello interno: feedback utenti con stato, lingua e contesto."""
        from wiki_assistant.feedback import summary

        if not _admin_authorized(request):
            return HTMLResponse(
                "<h1 style='font-family:sans-serif;padding:40px'>401 — credenziali richieste</h1>",
                status_code=401,
                headers={"WWW-Authenticate": 'Basic realm="Wiki Assistant Admin"'},
            )

        data = summary(100, status=status, language=lang)
        totals = data.get("totals", {})
        up = totals.get("up", 0)
        down = totals.get("down", 0)
        open_count = data.get("open", 0)
        resolved_count = data.get("resolved", 0)

        LANG_INFO = {
            "it": ("🇮🇹", "IT"), "en": ("🇬🇧", "EN"), "fr": ("🇫🇷", "FR"),
            "de": ("🇩🇪", "DE"), "nl": ("🇳🇱", "NL"),
        }

        rows = []
        for item in data.get("latest_negative", []):
            when = time.strftime("%d/%m %H:%M", time.localtime(item.get("ts") or 0))
            flag, code = LANG_INFO.get((item.get("language") or "")[:2], ("", item.get("language") or "?"))
            question = html_escape(item.get("question") or "")
            answer = html_escape(item.get("answer") or "")
            comment = html_escape(item.get("comment") or "")
            is_open = (item.get("status") or "open") != "resolved"
            resolved_lang = (item.get("resolved_lang") or "").upper()

            status_html = (
                '<span class="st open">Da rivedere</span>' if is_open
                else f'<span class="st done">Risolto{' · ' + resolved_lang if resolved_lang else ''}</span>'
            )
            comment_html = f'<div class="comment">💬 {comment}</div>' if comment else ""

            options = "".join(
                f'<option value="{k}"{" selected" if k == (item.get("language") or "")[:2] else ""}>{v[1]}</option>'
                for k, v in LANG_INFO.items()
            )
            if is_open:
                action = (
                    f'<form method="post" action="/admin/resolve" class="inline">'
                    f'<input type="hidden" name="feedback_id" value="{item.get("id")}">'
                    f'<input type="hidden" name="status" value="{html_escape(status)}">'
                    f'<input type="hidden" name="lang_filter" value="{html_escape(lang)}">'
                    f'<select name="resolved_lang" title="Lingua sistemata">{options}</select>'
                    f'<button type="submit" class="btn ok">Segna risolto</button>'
                    f'</form>'
                )
            else:
                action = (
                    f'<form method="post" action="/admin/resolve" class="inline">'
                    f'<input type="hidden" name="feedback_id" value="{item.get("id")}">'
                    f'<input type="hidden" name="reopen" value="1">'
                    f'<input type="hidden" name="status" value="{html_escape(status)}">'
                    f'<input type="hidden" name="lang_filter" value="{html_escape(lang)}">'
                    f'<button type="submit" class="btn">Riapri</button>'
                    f'</form>'
                )

            rows.append(
                f'<div class="item{"" if is_open else " done"}">'
                f'<div class="head">{status_html}'
                f'<span class="lang">{flag} {code}</span>'
                f'<span class="when">{when}</span>'
                f'<span class="grow"></span>{action}</div>'
                f'{comment_html}'
                f'<div class="q">{question}</div>'
                f'<details><summary>Vedi contesto della risposta</summary><div class="a">{answer}</div></details>'
                f'</div>'
            )

        body = "".join(rows) or '<div class="empty">Nessun feedback con questi filtri. 🎉</div>'

        def opt(value, current, label):
            return f'<option value="{value}"{" selected" if value == current else ""}>{label}</option>'

        document = f"""<!DOCTYPE html>
<html lang="it"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Admin · Wiki Assistant</title>
<link rel="icon" href="/img/favicon.png">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700&display=swap">
<style>
 *{{box-sizing:border-box}}
 body{{margin:0;background:#f3f5f6;font-family:'Montserrat',Helvetica,Arial,sans-serif;color:#323232}}
 header{{background:#323232;color:#fff;padding:14px 20px;display:flex;align-items:center;gap:12px}}
 .brand{{flex:1;min-width:0}}
 .brand-t{{font-size:15px;font-weight:700;display:block}}
 .brand-s{{font-size:11px;opacity:.65;display:block;margin-top:1px}}
 .badge-admin{{background:#79CAF7;color:#0b2a3d;border-radius:20px;padding:3px 10px;font-size:10px;font-weight:700;letter-spacing:.5px;text-transform:uppercase}}
 .back{{display:inline-flex;align-items:center;gap:6px;background:rgba(255,255,255,.12);color:#fff;text-decoration:none;padding:8px 14px;border-radius:22px;font-size:12.5px;font-weight:600}}
 .back:hover{{background:rgba(255,255,255,.2)}}
 .wrap{{max-width:940px;margin:0 auto;padding:22px 16px 40px}}
 .lead{{font-size:13.5px;color:#5c6773;margin:0 0 14px}}
 .stat{{display:flex;gap:12px;margin-bottom:14px;flex-wrap:wrap}}
 .pill{{background:#fff;border-radius:14px;padding:12px 18px;box-shadow:0 1px 3px rgba(0,0,0,.06);font-size:12.5px;color:#5c6773}}
 .pill b{{font-size:20px;display:block;color:#323232;margin-top:2px}}
 .filters{{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}}
 .filters select{{background:#fff;border:1px solid #dbe2e8;border-radius:10px;padding:8px 10px;font-family:inherit;font-size:13px;color:#323232;cursor:pointer}}
 .item{{background:#fff;border-radius:14px;padding:14px 16px;margin-bottom:12px;box-shadow:0 1px 3px rgba(0,0,0,.06);border-left:4px solid #e5484d}}
 .item.done{{border-left-color:#1f8a4c;opacity:.75}}
 .head{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}}
 .st{{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.4px;padding:3px 9px;border-radius:20px}}
 .st.open{{background:#fdecec;color:#c8342f}}
 .st.done{{background:#e8f6ee;color:#1f8a4c}}
 .lang{{font-size:11px;font-weight:700;color:#5c6773;background:#f1f4f7;border-radius:6px;padding:2px 7px}}
 .when{{font-size:11.5px;color:#8a9a95}}
 .grow{{flex:1}}
 .comment{{background:#fff7e8;border:1px solid #ffd9a3;color:#8a5a00;border-radius:10px;padding:10px 12px;font-weight:600;font-size:13.5px;margin-bottom:8px;line-height:1.45}}
 .q{{font-weight:700;font-size:14.5px;line-height:1.4;margin-bottom:6px}}
 details summary{{cursor:pointer;font-size:12.5px;color:#1f6fd0;font-weight:600;outline:none}}
 .a{{margin-top:8px;background:#f7f9fa;border-radius:10px;padding:10px 12px;font-size:12.5px;color:#4a5560;line-height:1.55;white-space:pre-wrap}}
 .inline{{display:inline-flex;gap:6px;align-items:center}}
 .inline select{{background:#fff;border:1px solid #dbe2e8;border-radius:8px;padding:5px 8px;font-family:inherit;font-size:12px;cursor:pointer}}
 .btn{{background:#f1f4f7;color:#323232;border:none;border-radius:8px;padding:6px 11px;font-family:inherit;font-size:12px;font-weight:600;cursor:pointer}}
 .btn:hover{{background:#e6ebf0}}
 .btn.ok{{background:#79CAF7;color:#fff}}
 .btn.ok:hover{{filter:brightness(.95)}}
 .empty{{background:#fff;border-radius:14px;padding:34px;text-align:center;color:#6b7683;font-size:14px}}
 footer{{text-align:center;color:#8a9a95;font-size:11.5px;padding:12px 0 0}}
</style></head><body>
<header>
  <div class="brand">
    <span class="brand-t">Wiki Assistant</span>
    <span class="brand-s">Nexxchange · pannello interno</span>
  </div>
  <span class="badge-admin">Admin</span>
  <a class="back" href="/chat">← Torna alla chat</a>
</header>
<div class="wrap">
 <p class="lead">Feedback lasciati dagli utenti. Servono a capire quale pagina della wiki va migliorata: l'assistente non cambia da solo.</p>
 <div class="stat">
  <div class="pill">👍 Risposte utili<b>{up}</b></div>
  <div class="pill">👎 Totali<b>{down}</b></div>
  <div class="pill">Da rivedere<b>{open_count}</b></div>
  <div class="pill">Risolti<b>{resolved_count}</b></div>
 </div>
 <form method="get" action="/admin" class="filters">
  <select name="status" onchange="this.form.submit()">
    {opt("open", status, "Da rivedere")}
    {opt("resolved", status, "Risolti")}
    {opt("all", status, "Tutti")}
  </select>
  <select name="lang" onchange="this.form.submit()">
    {opt("all", lang, "Tutte le lingue")}
    {opt("it", lang, "🇮🇹 Italiano")}
    {opt("en", lang, "🇬🇧 English")}
    {opt("fr", lang, "🇫🇷 Français")}
    {opt("de", lang, "🇩🇪 Deutsch")}
    {opt("nl", lang, "🇳🇱 Nederlands")}
  </select>
 </form>
 {body}
 <footer>Le modifiche alla wiki vengono riprese dall'assistente entro ~30 minuti.</footer>
</div></body></html>"""

        return HTMLResponse(document, headers={"Cache-Control": "no-store"})

    @app.post("/admin/resolve")
    async def admin_resolve(request: Request):
        """Segna un feedback come risolto (o lo riapre)."""
        from fastapi.responses import RedirectResponse

        from wiki_assistant.feedback import set_status

        if not _admin_authorized(request):
            return HTMLResponse("401", status_code=401)

        form = await request.form()
        try:
            feedback_id = int(str(form.get("feedback_id", "0")))
        except ValueError:
            feedback_id = 0

        if feedback_id:
            reopen = str(form.get("reopen", "")) == "1"
            set_status(
                feedback_id,
                resolved=not reopen,
                language=str(form.get("resolved_lang", "")),
            )

        status_filter = str(form.get("status", "open"))
        lang_filter = str(form.get("lang_filter", "all"))
        return RedirectResponse(
            url=f"/admin?status={status_filter}&lang={lang_filter}",
            status_code=303,
        )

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
