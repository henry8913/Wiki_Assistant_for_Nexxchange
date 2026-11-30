"""Integrazione Slack (Socket Mode).

Stesso assistente della chat web, ma dentro Slack: menzioni nei canali e
messaggi diretti. La Socket Mode apre una connessione in uscita verso Slack,
quindi non serve esporre un endpoint pubblico né gestire il signing secret.

Variabili d'ambiente:
    SLACK_BOT_TOKEN  (xoxb-...)  — per inviare messaggi
    SLACK_APP_TOKEN  (xapp-...)  — per aprire la Socket Mode
"""

import asyncio
import json
import re

import httpx
import websockets

from wiki_assistant.agent import get_agent
from wiki_assistant.config import SLACK_APP_TOKEN, SLACK_BOT_TOKEN

API = "https://slack.com/api"
SUPPORTED_LANGS = ("it", "en", "fr", "de", "nl")
MAX_PART = 3200          # Slack: messaggi lunghi divisi in più parti
MAX_IMAGES = 3           # come nella chat web

_task: asyncio.Task | None = None
_bot_user_id = ""
_seen: set[str] = set()
_lang_cache: dict[str, str] = {}

_IMG_RE = re.compile(r"!\[([^\]]*)\]\((https?://[^)\s]+)\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_MENTION_RE = re.compile(r"<@[^>]+>")


def enabled() -> bool:
    return bool(SLACK_BOT_TOKEN and SLACK_APP_TOKEN)


# ---------------------------------------------------------------------------
# Slack API
# ---------------------------------------------------------------------------
async def _api(method: str, **payload) -> dict:
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                f"{API}/{method}",
                headers={"Authorization": f"Bearer {SLACK_BOT_TOKEN}"},
                json=payload,
            )
            data = response.json()
    except Exception as exc:
        print(f"[slack] {method}: {exc}", flush=True)
        return {"ok": False, "error": "http"}
    if not data.get("ok"):
        print(f"[slack] {method} errore: {data.get('error')}", flush=True)
    return data


async def _post(channel: str, text: str, thread_ts: str | None = None, blocks=None) -> dict:
    payload = {"channel": channel, "text": text}
    if thread_ts:
        payload["thread_ts"] = thread_ts
    if blocks:
        payload["blocks"] = blocks
    return await _api("chat.postMessage", **payload)


async def _update(channel: str, ts: str, text: str, blocks=None) -> dict:
    payload = {"channel": channel, "ts": ts, "text": text}
    if blocks:
        payload["blocks"] = blocks
    return await _api("chat.update", **payload)


async def _user_lang(user_id: str) -> str:
    """Lingua dell'utente Slack (it/en/fr/de/nl), se disponibile."""
    if not user_id:
        return ""
    if user_id in _lang_cache:
        return _lang_cache[user_id]
    data = await _api("users.info", user=user_id)
    locale = ((data.get("user") or {}).get("locale") or "")[:2].lower()
    lang = locale if locale in SUPPORTED_LANGS else ""
    _lang_cache[user_id] = lang
    return lang


# ---------------------------------------------------------------------------
# Formattazione: markdown -> Slack mrkdwn
# ---------------------------------------------------------------------------
def format_for_slack(markdown: str) -> tuple[str, list[dict]]:
    text = markdown or ""
    images: list[dict] = []

    def grab(match):
        if len(images) < MAX_IMAGES:
            images.append(
                {
                    "url": match.group(2),
                    "alt": (match.group(1) or "screenshot")[:1900],
                }
            )
        return ""

    text = _IMG_RE.sub(grab, text)
    text = _LINK_RE.sub(lambda m: f"<{m.group(2)}|{m.group(1)}>", text)
    text = re.sub(r"\*\*([^*\n]+)\*\*", r"*\1*", text)
    text = re.sub(r"(?m)^#{1,6}\s*(.+)$", r"*\1*", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, images


def split_text(text: str, limit: int = MAX_PART) -> list[str]:
    parts: list[str] = []
    buffer = ""
    for block in text.split("\n\n"):
        while len(block) > limit:
            cut = block.rfind("\n", 0, limit)
            if cut <= 0:
                cut = limit
            parts.append(block[:cut].strip())
            block = block[cut:].lstrip()
        candidate = f"{buffer}\n\n{block}".strip() if buffer else block
        if len(candidate) > limit:
            parts.append(buffer.strip())
            buffer = block
        else:
            buffer = candidate
    if buffer.strip():
        parts.append(buffer.strip())
    return [p for p in parts if p] or [""]


def image_blocks(images: list[dict]) -> list[dict] | None:
    if not images:
        return None
    return [
        {
            "type": "image",
            "image_url": image["url"],
            "alt_text": image["alt"] or "screenshot",
        }
        for image in images
    ]


# ---------------------------------------------------------------------------
# Risposta
# ---------------------------------------------------------------------------
async def answer_and_post(
    question: str,
    channel: str,
    thread_ts: str | None,
    session_id: str,
    lang: str = "",
) -> None:
    placeholder = await _post(channel, "🔎 Cerco nel wiki…", thread_ts)
    ts = placeholder.get("ts") or ""

    try:
        run = await get_agent().arun(
            question,
            session_id=session_id,
            dependencies={"language": lang} if lang else None,
        )
        content = (getattr(run, "content", "") or "").strip()
    except Exception as exc:
        print(f"[slack] agente: {exc}", flush=True)
        if ts:
            await _update(channel, ts, "⚠️ Qualcosa è andato storto. Riprova tra poco.")
        return

    if not content:
        content = "Non ho trovato una risposta utile nel wiki."

    text, images = format_for_slack(content)
    parts = split_text(text)
    blocks = image_blocks(images)

    # Il primo pezzo porta anche le immagini; i successivi restano testo.
    if ts:
        await _update(channel, ts, parts[0], blocks)
    else:
        await _post(channel, parts[0], thread_ts, blocks)

    # Nei canali si continua nel thread; in DM i pezzi restano messaggi normali.
    for part in parts[1:]:
        await _post(channel, part, thread_ts)


# ---------------------------------------------------------------------------
# Eventi
# ---------------------------------------------------------------------------
async def _handle(event: dict) -> None:
    if event.get("bot_id") or event.get("subtype"):
        return
    user = event.get("user") or ""
    if not user or user == _bot_user_id:
        return
    channel = event.get("channel") or ""
    if not channel:
        return

    kind = event.get("type")
    if kind == "app_mention":
        text = _MENTION_RE.sub("", event.get("text") or "").strip()
        thread = event.get("thread_ts") or event.get("ts")
        session = f"slack:{channel}:{thread}"
    elif kind == "message" and event.get("channel_type") == "im":
        text = (event.get("text") or "").strip()
        thread = event.get("thread_ts")
        session = f"slack:im:{user}"
    else:
        return

    if not text:
        text = "Ciao! Fammi una domanda sul manuale GolfSuite."

    lang = await _user_lang(user)
    await answer_and_post(text, channel, thread, session, lang)


async def _safe_handle(event: dict) -> None:
    try:
        await _handle(event)
    except Exception as exc:
        print(f"[slack] evento: {exc}", flush=True)


# ---------------------------------------------------------------------------
# Socket Mode
# ---------------------------------------------------------------------------
async def _connect_once() -> None:
    async with httpx.AsyncClient(timeout=30) as client:
        response = await client.post(
            f"{API}/apps.connections.open",
            headers={"Authorization": f"Bearer {SLACK_APP_TOKEN}"},
        )
        data = response.json()

    if not data.get("ok") or not data.get("url"):
        raise RuntimeError(f"apps.connections.open: {data.get('error')}")

    async with websockets.connect(
        data["url"], ping_interval=30, ping_timeout=15, max_size=4 * 1024 * 1024
    ) as ws:
        print("[slack] Socket Mode connesso", flush=True)
        async for raw in ws:
            message = json.loads(raw)
            kind = message.get("type")

            if kind == "hello":
                continue
            if kind == "disconnect":
                print(f"[slack] disconnect: {message.get('reason')}", flush=True)
                return

            envelope = message.get("envelope_id")
            if envelope:
                # Slack vuole l'ack entro 3 secondi: rispondo subito, poi elaboro.
                await ws.send(json.dumps({"envelope_id": envelope}))

            if kind != "events_api":
                continue

            payload = message.get("payload") or {}
            if payload.get("type") != "event_callback":
                continue

            event_id = payload.get("event_id") or ""
            if event_id:
                if event_id in _seen:
                    continue
                _seen.add(event_id)
                if len(_seen) > 500:
                    _seen.clear()

            asyncio.create_task(_safe_handle(payload.get("event") or {}))


async def _run_forever() -> None:
    delay = 2
    while True:
        try:
            await _connect_once()
            delay = 2
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            print(f"[slack] connessione: {exc} (riprovo tra {delay}s)", flush=True)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)


async def start() -> None:
    """Avvia il client Slack (no-op se i token non sono configurati)."""
    global _task, _bot_user_id
    if not enabled() or _task:
        return
    info = await _api("auth.test")
    _bot_user_id = info.get("user_id") or ""
    print(f"[slack] avvio per {info.get('user')} ({info.get('team')})", flush=True)
    _task = asyncio.create_task(_run_forever())


async def stop() -> None:
    global _task
    if _task:
        _task.cancel()
        try:
            await _task
        except asyncio.CancelledError:
            pass
        _task = None
