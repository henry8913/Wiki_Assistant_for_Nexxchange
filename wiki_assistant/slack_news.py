"""Note di rilascio su Slack: testo con bandiere, menu a tendina, notifica automatica.

Usato da:
- `/wiki-news` (slack_bot)
- selezione della release dal menu (slack_bot)
- notifica automatica quando l'ingestion registra una release (run_ingest)
"""

import time
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from wiki_assistant.changelog import recent_releases
from wiki_assistant.config import (
    SLACK_BOT_TOKEN,
    SLACK_HOME_CHANNEL,
    SLACK_NEWS_CHANNEL,
)

TZ = ZoneInfo("Europe/Amsterdam")

# Spazio Confluence -> bandiera (come sul web)
SPACE_FLAG = {
    "GOLIT": "🇮🇹",
    "GOLFR": "🇫🇷",
    "GSE": "🇬🇧",
    "GOL": "🇩🇪",
    "GSN2": "🇳🇱",
    "GSN": "🇳🇱",
    "POR": "🇩🇪",
    "POREN": "🇬🇧",
    "PORFR": "🇫🇷",
    "PORIT": "🇮🇹",
    "PORNL": "🇳🇱",
    "NA": "🧩",
    "PDF": "📄",
    "WEB": "🌐",
}

LABELS = {
    "en": {
        "title": "Release notes",
        "pick": "Pick a release",
        "added": "🆕 new",
        "updated": "✏️ updated",
        "removed": "🗑️ removed",
        "latest": "latest",
        "changes": "changes",
        "nothing": "No recent updates.",
        "website": "website",
        "pages": "pages",
    },
    "it": {
        "title": "Note di rilascio",
        "pick": "Scegli una release",
        "added": "🆕 nuova",
        "updated": "✏️ aggiornata",
        "removed": "🗑️ rimossa",
        "latest": "più recente",
        "changes": "modifiche",
        "nothing": "Nessuna novità recente.",
        "website": "sito",
        "pages": "pagine",
    },
    "de": {
        "title": "Versionshinweise",
        "pick": "Release wählen",
        "added": "🆕 neu",
        "updated": "✏️ aktualisiert",
        "removed": "🗑️ entfernt",
        "latest": "neueste",
        "changes": "Änderungen",
        "nothing": "Keine neuen Änderungen.",
        "website": "Website",
        "pages": "Seiten",
    },
    "fr": {
        "title": "Notes de version",
        "pick": "Choisir une release",
        "added": "🆕 nouvelle",
        "updated": "✏️ mise à jour",
        "removed": "🗑️ supprimée",
        "latest": "plus récente",
        "changes": "modifications",
        "nothing": "Aucune nouveauté récente.",
        "website": "site",
        "pages": "pages",
    },
    "nl": {
        "title": "Releaseopmerkingen",
        "pick": "Kies een release",
        "added": "🆕 nieuw",
        "updated": "✏️ bijgewerkt",
        "removed": "🗑️ verwijderd",
        "latest": "nieuwste",
        "changes": "wijzigingen",
        "nothing": "Geen recente wijzigingen.",
        "website": "website",
        "pages": "pagina's",
    },
}


def _labels(lang: str) -> dict:
    return LABELS.get((lang or "en")[:2]) or LABELS["en"]


def when(ts) -> str:
    try:
        return datetime.fromtimestamp(float(ts or 0), TZ).strftime("%d/%m/%Y · %H:%M")
    except Exception:
        return ""


def release_items(rel: dict) -> list[dict]:
    """Elementi di una release, in ordine: aggiunte, aggiornate, rimosse, sito."""
    items: list[dict] = []
    for kind in ("added", "updated", "removed"):
        for x in rel.get(kind) or []:
            items.append(
                {
                    "kind": kind,
                    "title": str(x.get("title") or "").strip(),
                    "space": str(x.get("space") or "").upper(),
                    "url": str(x.get("url") or ""),
                }
            )
    website = int(rel.get("website") or 0)
    if website:
        items.append(
            {
                "kind": "website",
                "title": "nexxchange.com",
                "space": "WEB",
                "url": "https://www.nexxchange.com",
                "count": website,
            }
        )
    return items


def real_releases(limit: int = 10) -> list[dict]:
    """Ultime release che hanno davvero qualcosa da mostrare."""
    out = []
    for rel in recent_releases(max(limit * 2, 20)):
        if release_items(rel):
            out.append(rel)
        if len(out) >= limit:
            break
    return out


def render_release(rel: dict, lang: str = "en", latest: bool = False) -> str:
    L = _labels(lang)
    lines = []
    head = f"*{when(rel.get('ts'))}*"
    if latest:
        head += f"  · 🔝 _{L['latest']}_"
    lines.append(head)
    for it in release_items(rel):
        flag = SPACE_FLAG.get(it["space"], "")
        space = f"{flag} *{it['space']}*" if it["space"] else ""
        if it["kind"] == "website":
            tag = L["updated"]
            title = f"<{it['url']}|{it['title']}>"
            count = it.get("count") or 0
            extra = f" ({count} {L['pages']})" if count else ""
            lines.append(f"• {tag} {space} — {title}{extra}")
            continue
        tag = L.get(it["kind"], it["kind"])
        title = (
            f"<{it['url']}|{it['title']}>" if it["url"] else it["title"]
        ) or "(senza titolo)"
        lines.append(f"• {tag} {space} — {title}")
    return "\n".join(lines)


def _split(text: str, limit: int = 3500) -> list[str]:
    parts, buf = [], ""
    for line in text.split("\n"):
        if len(buf) + len(line) + 1 > limit and buf:
            parts.append(buf)
            buf = line
        else:
            buf = f"{buf}\n{line}" if buf else line
    if buf:
        parts.append(buf)
    return parts


def _release_option(rel: dict, lang: str, latest: bool) -> dict:
    L = _labels(lang)
    n = len(release_items(rel))
    label = f"{when(rel.get('ts'))} · {n} {L['changes']}" + (" 🔝" if latest else "")
    return {
        "text": {"type": "plain_text", "text": label[:75]},
        "value": str(rel.get("ts") or ""),
    }


def build_box(lang: str, releases: list[dict], selected_ts: str = "") -> tuple[str, list[dict] | None]:
    """(testo fallback, blocchi) per /wiki-news con menu a tendina."""
    L = _labels(lang)
    if not releases:
        return L["nothing"], None

    chosen = next(
        (r for r in releases if str(r.get("ts")) == str(selected_ts)), releases[0]
    )
    blocks: list[dict] = [
        {"type": "header", "text": {"type": "plain_text", "text": f"📣 {L['title']}"}}
    ]
    options = [_release_option(r, lang, i == 0) for i, r in enumerate(releases[:20])]
    if options:
        initial = next(
            (o for o in options if o["value"] == str(chosen.get("ts"))), options[0]
        )
        blocks.append(
            {
                "type": "actions",
                "block_id": "news",
                "elements": [
                    {
                        "type": "static_select",
                        "action_id": "news_select",
                        "placeholder": {"type": "plain_text", "text": L["pick"]},
                        "options": options,
                        "initial_option": initial,
                    }
                ],
            }
        )

    md = render_release(chosen, lang, latest=(chosen is releases[0]))
    chunk = ""
    for line in md.split("\n"):
        if len(chunk) + len(line) + 1 > 2500 and chunk:
            blocks.append({"type": "markdown", "text": chunk})
            chunk = line
        else:
            chunk = f"{chunk}\n{line}" if chunk else line
    if chunk:
        blocks.append({"type": "markdown", "text": chunk})

    fallback = f"📣 {L['title']}\n{md}"[:3900]
    return fallback, blocks


def _post(token: str, channel: str, text: str) -> bool:
    try:
        r = httpx.post(
            "https://slack.com/api/chat.postMessage",
            headers={"Authorization": f"Bearer {token}"},
            json={"channel": channel, "text": text},
            timeout=30,
        )
        ok = bool(r.json().get("ok"))
        if not ok:
            print(f"[slack] notifica release: {r.json().get('error')}", flush=True)
        return ok
    except Exception as exc:
        print(f"[slack] notifica release: {exc}", flush=True)
        return False


def notify_release(release: dict) -> bool:
    """Posta la release nel canale di default (chiamata dall'ingestion).

    Messaggio in inglese (il canale e' internazionale), bandiere per lingua.
    Ritorna True se il messaggio e' stato inviato.
    """
    token = SLACK_BOT_TOKEN
    channel = SLACK_NEWS_CHANNEL or SLACK_HOME_CHANNEL
    if not token or not channel or not release:
        return False
    if not release_items(release):
        return False
    text = "📣 *Wiki updated*\n" + render_release(release, "en", latest=False)
    ok = True
    for part in _split(text):
        ok = _post(token, channel, part) and ok
    return ok
