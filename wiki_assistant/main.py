import asyncio
import base64
from contextlib import asynccontextmanager
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from collections import defaultdict
from html import escape as html_escape
from pathlib import Path
from urllib.parse import urlencode

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.cors import CORSMiddleware

from agno.os.app import AgentOS

from wiki_assistant.agent import get_agent
from wiki_assistant.config import (
    ADMIN_SESSION_SECRET,
    ADMIN_USERS,
    APP_ENV,
    CHAT_URL,
    HOST,
    PORT,
    SLACK_INVITE_URL,
    WEBHOOK_SECRET,
)
from wiki_assistant.db import session_db
from wiki_assistant.knowledge import get_wiki_knowledge
from wiki_assistant.webhooks import notify as notify_confluence_event
from wiki_assistant.webhooks import status as webhook_status

agent = get_agent()
agent.db = session_db
agent.add_history_to_context = True
agent.num_history_runs = 10

knowledge = get_wiki_knowledge()

agent_os = AgentOS(
    agents=[agent],
    knowledge=[knowledge],
)

app = agent_os.get_app()


@app.middleware("http")
async def _security_headers(request, call_next):
    """Header di sicurezza di base (e niente cache sulle pagine admin)."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    if request.url.path.startswith("/admin"):
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Cache-Control", "no-store")
    return response


ADMIN_COOKIE = "wa_admin"
ADMIN_SESSION_SECONDS = 8 * 3600
ADMIN_UI_LANGS = ("it", "en", "fr", "de", "nl")

LOGIN_I18N = {
    "it": {
        "title": "Accedi",
        "sub": "pannello interno",
        "h1": "Accedi",
        "lead": "Pannello interno: feedback degli utenti e stato della wiki.",
        "user": "Utente",
        "pass": "Password",
        "enter": "Entra",
        "back": "← Torna alla chat",
        "footer": "Accesso riservato al team Nexxchange.",
        "err1": "Utente o password non corretti.",
        "err2": "Troppi tentativi. Riprova tra qualche minuto.",
    },
    "en": {
        "title": "Sign in",
        "sub": "internal panel",
        "h1": "Sign in",
        "lead": "Internal panel: user feedback and wiki status.",
        "user": "Username",
        "pass": "Password",
        "enter": "Sign in",
        "back": "← Back to chat",
        "footer": "Access restricted to the Nexxchange team.",
        "err1": "Wrong username or password.",
        "err2": "Too many attempts. Try again in a few minutes.",
    },
    "fr": {
        "title": "Connexion",
        "sub": "panneau interne",
        "h1": "Connexion",
        "lead": "Panneau interne : retours des utilisateurs et état du wiki.",
        "user": "Utilisateur",
        "pass": "Mot de passe",
        "enter": "Se connecter",
        "back": "← Retour au chat",
        "footer": "Accès réservé à l'équipe Nexxchange.",
        "err1": "Utilisateur ou mot de passe incorrect.",
        "err2": "Trop de tentatives. Réessayez dans quelques minutes.",
    },
    "de": {
        "title": "Anmelden",
        "sub": "internes Panel",
        "h1": "Anmelden",
        "lead": "Internes Panel: Nutzer-Feedback und Wiki-Status.",
        "user": "Benutzer",
        "pass": "Passwort",
        "enter": "Anmelden",
        "back": "← Zurück zum Chat",
        "footer": "Zugang nur für das Nexxchange-Team.",
        "err1": "Benutzername oder Passwort falsch.",
        "err2": "Zu viele Versuche. Bitte in einigen Minuten erneut versuchen.",
    },
    "nl": {
        "title": "Inloggen",
        "sub": "intern paneel",
        "h1": "Inloggen",
        "lead": "Intern paneel: feedback van gebruikers en wikistatus.",
        "user": "Gebruiker",
        "pass": "Wachtwoord",
        "enter": "Inloggen",
        "back": "← Terug naar de chat",
        "footer": "Alleen toegankelijk voor het Nexxchange-team.",
        "err1": "Gebruiker of wachtwoord onjuist.",
        "err2": "Te veel pogingen. Probeer het over enkele minuten opnieuw.",
    },
}


def _admin_lang(request: Request) -> str:
    """Lingua del pannello: cookie, poi lingua del browser, poi italiano."""
    cookie = (request.cookies.get("wa_admin_lang") or "").lower()[:2]
    if cookie in LOGIN_I18N:
        return cookie
    for part in (request.headers.get("accept-language") or "").split(","):
        code = part.split(";")[0].strip().lower()[:2]
        if code in LOGIN_I18N:
            return code
    return "it"


def _admin_credentials() -> dict[str, str]:
    users = {}
    for pair in (ADMIN_USERS or "").split(","):
        if ":" in pair:
            user, _, password = pair.partition(":")
            user, password = user.strip(), password.strip()
            if user and password:
                users[user] = password
    return users


def _session_secret() -> bytes:
    return (ADMIN_SESSION_SECRET or WEBHOOK_SECRET or "insecure-dev-secret").encode()


def _make_session(user: str) -> str:
    expires = int(time.time()) + ADMIN_SESSION_SECONDS
    payload = f"{user}|{expires}"
    signature = hmac.new(_session_secret(), payload.encode(), hashlib.sha256).hexdigest()
    token = base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")
    return f"{token}.{signature}"


def _read_session(request: Request) -> str | None:
    """Utente della sessione, oppure None.

    Tutto è dentro il try: un cookie manomesso non deve mai produrre un 500.
    """
    token = request.cookies.get(ADMIN_COOKIE, "")
    if "." not in token or len(token) > 512:
        return None
    try:
        encoded, _, signature = token.rpartition(".")
        payload = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)).decode()
        expected = hmac.new(
            _session_secret(), payload.encode(), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(signature, expected):
            return None
        user, _, expires = payload.partition("|")
        if int(expires or 0) < time.time():
            return None
    except Exception:
        return None
    # un utente rimosso da ADMIN_USERS perde subito l'accesso
    if not user or user not in _admin_credentials():
        return None
    return user


def _admin_user(request: Request) -> str | None:
    # Solo sessione (cookie firmato). Il vecchio Basic è disattivato: altrimenti
    # il browser, che tiene in cache le credenziali, riautentica da solo e il
    # pulsante "Esci" sembra non funzionare.
    return _read_session(request)


def _admin_cookie_secure() -> bool:
    return APP_ENV == "production"


# --- protezione da forza bruta / abuso (in memoria, per processo) ---
_ATTEMPTS: dict[str, list[float]] = defaultdict(list)
_ATTEMPTS_LOCK = threading.Lock()
LOGIN_MAX_FAILS = 6
LOGIN_WINDOW = 10 * 60
FEEDBACK_MAX = 40
FEEDBACK_WINDOW = 60


def _client_key(request: Request) -> str:
    """IP del client, senza fidarsi del primo X-Forwarded-For (falsificabile)."""
    cf = (request.headers.get("cf-connecting-ip") or "").strip()
    if cf:
        return cf[:64]
    hops = [h.strip() for h in (request.headers.get("x-forwarded-for") or "").split(",") if h.strip()]
    if hops:
        return hops[-1][:64]
    return (request.client.host if request.client else "?")[:64]


def _too_many(key: str, limit: int, window: int) -> bool:
    now = time.time()
    with _ATTEMPTS_LOCK:
        hits = [t for t in _ATTEMPTS.get(key, []) if now - t < window]
        if len(hits) >= limit:
            _ATTEMPTS[key] = hits
            return True
        hits.append(now)
        _ATTEMPTS[key] = hits
        if len(_ATTEMPTS) > 2000:  # pulizia: evita crescita illimitata
            for stale in [k for k, v in _ATTEMPTS.items() if not v or now - v[-1] > 3600]:
                _ATTEMPTS.pop(stale, None)
    return False


def _clear_attempts(key: str) -> None:
    with _ATTEMPTS_LOCK:
        _ATTEMPTS.pop(key, None)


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

    def _chat_html() -> str:
        html = (static_dir / "chat.html").read_text(encoding="utf-8")
        # aggiunge ?v=<hash> così il browser/CDN scarica la versione nuova
        html = re.sub(
            r'(/static/(?:widget\.js|widget\.css))"',
            rf'\1?v={ASSET_VERSION}"',
            html,
        )
        return html

    CHAT_HEADERS = {
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0",
    }

    def _chat_response(request: Request, html: str) -> HTMLResponse:
        if request.method == "HEAD":
            return HTMLResponse("", headers=CHAT_HEADERS)
        return HTMLResponse(html, headers=CHAT_HEADERS)

    @app.api_route("/chat", methods=["GET", "HEAD"], response_class=HTMLResponse)
    async def chat_page(request: Request, web: str = ""):
        # Se CHAT_URL è impostato (es. il canale Slack), /chat reindirizza lì.
        # La chat web resta disponibile su /web e su /chat?web=1.
        if CHAT_URL and web != "1":
            # Pagina con i metatag (anteprima link WhatsApp/Slack/Telegram) che
            # porta su Slack via JS: un 302 secco faceva perdere l'anteprima.
            html = (static_dir / "chat_go.html").read_text(encoding="utf-8")
            html = html.replace("__CHAT_URL__", html_escape(CHAT_URL, quote=True))
            html = html.replace("__CHAT_URL_JS__", json.dumps(CHAT_URL))
            return _chat_response(request, html)
        return _chat_response(request, _chat_html())

    @app.api_route("/web", methods=["GET", "HEAD"], response_class=HTMLResponse)
    async def web_chat_page(request: Request):
        return _chat_response(request, _chat_html())

    @app.post("/slack/events")
    async def slack_events(request: Request):
        """Events API di Slack (verifica firma + challenge)."""
        from fastapi.responses import JSONResponse

        from wiki_assistant.slack_bot import handle_payload, verify_request

        body = await request.body()
        if not verify_request(
            body,
            request.headers.get("x-slack-request-timestamp", ""),
            request.headers.get("x-slack-signature", ""),
        ):
            return JSONResponse({"ok": False, "error": "firma non valida"}, status_code=401)

        try:
            payload = json.loads(body or b"{}")
        except Exception:
            return JSONResponse({"ok": False}, status_code=400)

        if payload.get("type") == "url_verification":
            return JSONResponse({"challenge": payload.get("challenge", "")})

        if payload.get("type") == "event_callback":
            asyncio.create_task(handle_payload(payload))

        return JSONResponse({"ok": True})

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
            length = int(request.headers.get("content-length") or 0)
        except ValueError:
            length = 0
        if length > 200_000:
            return JSONResponse({"ok": False, "error": "richiesta troppo grande"}, status_code=413)

        if _too_many(f"fb:{_client_key(request)}", FEEDBACK_MAX, FEEDBACK_WINDOW):
            return JSONResponse({"ok": False, "error": "troppe richieste"}, status_code=429)

        try:
            payload = await request.json()
        except Exception:
            payload = {}
        if not isinstance(payload, dict):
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
                comment=str(payload.get("comment") or "")[:1000],
                reporter=str(payload.get("reporter") or "")[:80],
                club=str(payload.get("club") or "")[:80],
            )
        except Exception as exc:
            print(f"[feedback] errore: {exc}", flush=True)
            return JSONResponse({"ok": False, "error": "salvataggio non riuscito"}, status_code=500)

        return JSONResponse({"ok": True})

    LOGIN_HTML = """<!DOCTYPE html>
<html lang="__LANG__"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__ · Wiki Assistant Admin</title>
<link rel="icon" href="/img/favicon.png">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700&display=swap">
<style>
 *{box-sizing:border-box}
 body{margin:0;min-height:100vh;display:flex;flex-direction:column;background:#f3f5f6;background-image:url('/img/background.jpg');background-size:cover;background-position:center;background-attachment:fixed;font-family:'Montserrat',Helvetica,Arial,sans-serif;color:#323232}
 body:before{content:"";position:fixed;inset:0;background:rgba(243,245,246,.82);z-index:0;pointer-events:none}
 header,div.wrap,footer{position:relative;z-index:1}
 header{background:#323232;color:#fff;padding:14px 20px;display:flex;align-items:center;gap:12px}
 .brand-t{font-size:15px;font-weight:700;display:block}
 .brand-s{font-size:11px;opacity:.65;display:block;margin-top:1px}
 .badge-admin{background:#79CAF7;color:#0b2a3d;border-radius:20px;padding:3px 10px;font-size:10px;font-weight:700;letter-spacing:.5px;text-transform:uppercase}
 .back{margin-left:auto;background:rgba(255,255,255,.12);color:#fff;text-decoration:none;padding:8px 14px;border-radius:22px;font-size:12.5px;font-weight:600}
 .back:hover{background:rgba(255,255,255,.2)}
 .wrap{flex:1;display:flex;align-items:center;justify-content:center;padding:24px}
 .card{background:#fff;border-radius:16px;box-shadow:0 10px 30px rgba(0,0,0,.10);padding:28px;width:100%;max-width:380px}
 h1{margin:0 0 6px;font-size:19px}
 p.sub{margin:0 0 20px;font-size:13px;color:#5f6b76}
 label{display:block;font-size:12px;font-weight:600;color:#5c6773;margin-bottom:6px}
 input{width:100%;border:1px solid #dbe2e8;border-radius:10px;padding:11px 12px;font-family:inherit;font-size:14px;color:#323232;outline:none;margin-bottom:14px}
 input:focus{border-color:#79CAF7;box-shadow:0 0 0 3px rgba(121,202,247,.25)}
 button{width:100%;background:#79CAF7;color:#fff;border:none;border-radius:10px;padding:12px;font-family:inherit;font-size:14px;font-weight:700;cursor:pointer}
 button:hover{filter:brightness(.96)}
 .err{background:#fdecec;color:#c8342f;border:1px solid #f6d3d2;border-radius:10px;padding:9px 12px;font-size:12.5px;margin-bottom:14px}
 footer{text-align:center;font-size:11.5px;color:#6b7683;padding:14px}
 .langs{display:flex;justify-content:center;gap:4px;margin-top:16px;border-top:1px solid #eef1f4;padding-top:12px}
 .langs a{font-size:10.5px;font-weight:700;letter-spacing:.5px;text-decoration:none;color:#8d99a4;padding:4px 7px;border-radius:6px}
 .langs a:hover{background:#f2f5f8;color:#3b464f}
 .langs a.on{background:#eaf6fe;color:#1c6ea4}
</style></head><body>
<header>
  <div><span class="brand-t">Wiki Assistant</span><span class="brand-s">Nexxchange · __SUB__</span></div>
  <span class="badge-admin">Admin</span>
  <a class="back" href="__CHAT_URL__" __TARGET__>__BACK__</a>
</header>
<div class="wrap">
  <form class="card" method="post" action="/admin/login">
    <h1>__H1__</h1>
    <p class="sub">__LEAD__</p>
    __ERROR__
    <label for="u">__USER__</label>
    <input id="u" name="username" autocomplete="username" autofocus required>
    <label for="p">__PASS__</label>
    <input id="p" name="password" type="password" autocomplete="current-password" required>
    <button type="submit">__ENTER__</button>
    <div class="langs">__LANGS__</div>
  </form>
</div>
<footer>__FOOTER__</footer>
</body></html>"""

    def _login_html(ui: str, err: str = "") -> str:
        t = LOGIN_I18N.get(ui, LOGIN_I18N["it"])
        if err == "2":
            error = f'<div class="err">{t["err2"]}</div>'
        elif err:
            error = f'<div class="err">{t["err1"]}</div>'
        else:
            error = ""
        langs = "".join(
            f'<a href="/admin/login?lang={code}"'
            f'{" class=\'on\'" if code == ui else ""}>{code.upper()}</a>'
            for code in ADMIN_UI_LANGS
        )
        chat_url = CHAT_URL or "/chat"
        target = 'target="_blank" rel="noopener"' if chat_url.startswith("http") else ""
        html = LOGIN_HTML
        for key, value in (
            ("__CHAT_URL__", html_escape(chat_url)),
            ("__TARGET__", target),
            ("__LANG__", ui),
            ("__TITLE__", html_escape(t["title"])),
            ("__SUB__", html_escape(t["sub"])),
            ("__H1__", html_escape(t["h1"])),
            ("__LEAD__", html_escape(t["lead"])),
            ("__USER__", html_escape(t["user"])),
            ("__PASS__", html_escape(t["pass"])),
            ("__ENTER__", html_escape(t["enter"])),
            ("__BACK__", html_escape(t["back"])),
            ("__FOOTER__", html_escape(t["footer"])),
            ("__ERROR__", error),
            ("__LANGS__", langs),
        ):
            html = html.replace(key, value)
        return html

    @app.get("/admin/login", response_class=HTMLResponse)
    async def admin_login_page(request: Request, err: str = "", lang: str = ""):
        from fastapi.responses import RedirectResponse

        choice = (lang or "").lower()[:2]
        if choice in LOGIN_I18N:
            redirect = RedirectResponse(url="/admin/login", status_code=303)
            redirect.set_cookie(
                "wa_admin_lang",
                choice,
                max_age=31536000,
                httponly=False,
                secure=_admin_cookie_secure(),
                samesite="lax",
                path="/",
            )
            return redirect
        if _admin_user(request):
            return RedirectResponse(url="/admin", status_code=303)
        return HTMLResponse(
            _login_html(_admin_lang(request), err),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/admin/login")
    async def admin_login(request: Request):
        from fastapi.responses import RedirectResponse

        form = await request.form()
        username = str(form.get("username", "")).strip()[:80]
        password = str(form.get("password", ""))[:200]

        key = f"login:{_client_key(request)}:{username.lower()}"
        if _too_many(key, LOGIN_MAX_FAILS, LOGIN_WINDOW):
            return RedirectResponse(url="/admin/login?err=2", status_code=303)
        expected = _admin_credentials().get(username)

        if not expected or not secrets.compare_digest(password, expected):
            return RedirectResponse(url="/admin/login?err=1", status_code=303)

        _clear_attempts(key)
        response = RedirectResponse(url="/admin", status_code=303)
        response.set_cookie(
            ADMIN_COOKIE,
            _make_session(username),
            max_age=ADMIN_SESSION_SECONDS,
            httponly=True,
            secure=_admin_cookie_secure(),
            samesite="lax",
            path="/",
        )
        return response

    @app.get("/admin/logout")
    async def admin_logout():
        from fastapi.responses import RedirectResponse

        response = RedirectResponse(url="/admin/login", status_code=303)
        response.delete_cookie(ADMIN_COOKIE, path="/")
        return response

    @app.get("/admin", response_class=HTMLResponse)
    async def admin_page(
        request: Request,
        status: str = "open",
        lang: str = "all",
        q: str = "",
        club: str = "all",
        resolver: str = "all",
    ):
        """Back-office: feedback, note di rilascio e conversazioni."""
        from fastapi.responses import RedirectResponse

        from wiki_assistant.admin_page import render as render_admin
        from wiki_assistant.feedback import clubs as feedback_clubs
        from wiki_assistant.feedback import resolvers as feedback_resolvers
        from wiki_assistant.feedback import summary

        user = _admin_user(request)
        if not user:
            return RedirectResponse(url="/admin/login", status_code=303)

        ui = _admin_lang(request)
        auto_lang = (request.cookies.get("wa_admin_lang") or "").lower()[:5] in ("", "auto")
        db_error = False
        club_options: list[dict] = []
        resolver_options: list[str] = []
        try:
            data = summary(100, status=status, language=lang, q=q, club=club, resolver=resolver)
            club_options = feedback_clubs()
            resolver_options = feedback_resolvers()
        except Exception as exc:  # DB giù: meglio una pagina che un 500
            print(f"[admin] lettura feedback fallita: {exc}", flush=True)
            data = {"totals": {}, "open": 0, "resolved": 0, "latest_negative": []}
            db_error = True

        return HTMLResponse(
            render_admin(
                user=user,
                ui=ui,
                status=status,
                lang=lang,
                q=q,
                club=club,
                resolver=resolver,
                club_options=club_options,
                resolver_options=resolver_options,
                data=data,
                chat_url=CHAT_URL or "/chat",
                slack_invite_url=SLACK_INVITE_URL,
                auto_lang=auto_lang,
                db_error=db_error,
                asset_version=ASSET_VERSION,
            ),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/admin/export.csv")
    async def admin_export(
        request: Request,
        status: str = "all",
        lang: str = "all",
        q: str = "",
        club: str = "all",
        resolver: str = "all",
    ):
        """Scarica i feedback in CSV."""
        import csv
        import io

        from fastapi.responses import RedirectResponse, Response

        from wiki_assistant.feedback import summary

        if not _admin_user(request):
            return RedirectResponse(url="/admin/login", status_code=303)

        try:
            data = summary(1000, status=status, language=lang, q=q, club=club, resolver=resolver)
        except Exception as exc:
            print(f"[admin] export CSV fallito: {exc}", flush=True)
            data = {"latest_negative": []}
        buffer = io.StringIO()
        writer = csv.writer(buffer, delimiter=";")
        writer.writerow([
            "data", "lingua", "stato", "segnalato_da", "club",
            "domanda", "commento", "risolto_lingua", "risolto_da", "risposta",
        ])
        def cell(value) -> str:
            """Testo sicuro per Excel: niente a capo, niente formule."""
            text = str(value or "").replace("\r", " ").replace("\n", " ").strip()
            if text[:1] in ("=", "+", "-", "@", "\t"):
                text = "'" + text
            return text

        for item in data.get("latest_negative", []):
            writer.writerow(
                [
                    time.strftime("%Y-%m-%d %H:%M", time.localtime(item.get("ts") or 0)),
                    cell(item.get("language")),
                    cell(item.get("status") or "open"),
                    cell(item.get("reporter")),
                    cell(item.get("club")),
                    cell(item.get("question")),
                    cell(item.get("comment")),
                    cell(item.get("resolved_lang")),
                    cell(item.get("resolved_by")),
                    cell(item.get("answer"))[:800],
                ]
            )

        # BOM: Excel apre correttamente accenti ed emoji
        return Response(
            content=buffer.getvalue().encode("utf-8-sig"),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": 'attachment; filename="feedback-wiki-assistant.csv"',
                "Cache-Control": "no-store",
            },
        )

    @app.post("/admin/resolve")
    async def admin_resolve(request: Request):
        """Segna un feedback come risolto (o lo riapre)."""
        from fastapi.responses import RedirectResponse

        from wiki_assistant.feedback import set_status

        if not _admin_user(request):
            from fastapi.responses import RedirectResponse

            return RedirectResponse(url="/admin/login", status_code=303)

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
                user=_admin_user(request) or "",
            )

        status_filter = str(form.get("status", "open"))[:16]
        lang_filter = str(form.get("lang_filter", "all"))[:8]
        club_filter = str(form.get("club_filter", "all"))[:80]
        resolver_filter = str(form.get("resolver_filter", "all"))[:80]
        search = str(form.get("q", ""))[:200]
        query = urlencode(
            {
                "status": status_filter,
                "lang": lang_filter,
                "q": search,
                "club": club_filter,
                "resolver": resolver_filter,
            }
        )
        return RedirectResponse(url=f"/admin?{query}", status_code=303)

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

# AgentOS definisce il proprio lifespan, quindi gli handler on_event non
# vengono eseguiti: avvolgiamo il lifespan esistente per avviare/fermare Slack.
_inner_lifespan = app.router.lifespan_context


@asynccontextmanager
async def _lifespan_with_slack(app_instance):
    async with _inner_lifespan(app_instance) as state:
        try:
            from wiki_assistant.slack_bot import start as slack_start

            await slack_start()
        except Exception as exc:
            print(f"[slack] avvio non riuscito: {exc}", flush=True)
        try:
            yield state
        finally:
            try:
                from wiki_assistant.slack_bot import stop as slack_stop

                await slack_stop()
            except Exception:
                pass


app.router.lifespan_context = _lifespan_with_slack


if __name__ == "__main__":
    agent_os.serve(
        app="wiki_assistant.main:app",
        host=HOST,
        port=PORT,
        reload=(APP_ENV == "development"),
    )
