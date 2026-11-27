from pathlib import Path

from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import FileResponse

from agno.os.app import AgentOS

from wiki_assistant.agent import get_agent
from wiki_assistant.config import APP_ENV, HOST, PORT, WEBHOOK_SECRET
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

static_dir = Path(__file__).parent / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    @app.get("/chat")
    async def chat_page():
        return FileResponse(str(static_dir / "chat.html"))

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

    @app.get("/hooks/status")
    async def webhook_status_page():
        return JSONResponse(webhook_status())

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
