"""Integrazione Slack (Socket Mode).

Stesso assistente della chat web, ma dentro Slack: menzioni nei canali e
messaggi diretti. La Socket Mode apre una connessione in uscita verso Slack,
quindi non serve esporre un endpoint pubblico né gestire il signing secret.

Variabili d'ambiente:
    SLACK_BOT_TOKEN  (xoxb-...)  — per inviare messaggi
    SLACK_APP_TOKEN  (xapp-...)  — per aprire la Socket Mode
"""

import asyncio
import hashlib
import hmac
import json
import re
import time

import httpx
import websockets
from sqlalchemy import create_engine, text

from wiki_assistant.agent import get_agent
from wiki_assistant.changelog import recent_releases
from wiki_assistant.config import (
    CHAT_URL,
    DATABASE_URL,
    PUBLIC_BASE_URL,
    SLACK_ALLOWED_CHANNEL,
    SLACK_APP_TOKEN,
    SLACK_BOT_TOKEN,
    SLACK_DM_ENABLED,
    SLACK_HOME_CHANNEL,
    SLACK_SIGNING_SECRET,
)

API = "https://slack.com/api"
SUPPORTED_LANGS = ("it", "en", "fr", "de", "nl")
MAX_PART = 3200          # Slack: messaggi lunghi divisi in più parti
MAX_IMAGES = 3           # come nella chat web

_task: asyncio.Task | None = None
_bot_user_id = ""
_workspace_url = "https://slack.com/"
_seen: set[str] = set()
_lang_cache: dict[str, str] = {}
_guided_at: dict[str, float] = {}
_last_lang: dict[str, str] = {}

_prefs_ready = False

# Testi brevi per i comandi, nella lingua dell'utente.
TEXTS = {
    "it": {
        "langSet": "✅ Lingua impostata: *{code}*",
        "langUsage": "Lingua attuale: *{current}*. Uso: `/wiki-lang it|en|fr|de|nl|auto`",
        "newsTitle": "📣 *Note di rilascio*",
        "noNews": "Nessuna novità recente.",
        "thinking": "⏳ Sto preparando la risposta…",
        "images": "🖼️ Screenshot dal wiki",
        "fbUp": "👍 Utile",
        "fbDown": "👎 Non utile",
        "fbThanks": "✅ Grazie per il feedback!",
        "onlyChannel": "Ciao! 👋 Le risposte sono qui: <#{channel}> — clicca il nome e scrivi la tua domanda lì.",
        "newsPdfs": '📄 PDF: {names}',
        "newsWebsite": '🌐 Sito web aggiornato ({n} pagine)',
        "memberWelcome": "👋 Benvenuto/a <@{user}>! Per fare una domanda qui, scrivi *@Wiki Assistant* + la domanda (digita `@Wiki` e scegli l'assistente dalla lista).",
        "homeIntro": "Ciao <@{user}>! 👋 Sono il *Wiki Assistant*: rispondo dal manuale GolfSuite, cito sempre la pagina e mostro gli screenshot. Posso leggere anche immagini e file (PDF, Excel, Word, testo).",
        "homeHow": "Per fare una domanda, menziona *@Wiki Assistant* in un canale — ad esempio in {channel} o in qualsiasi canale dove sono presente.",
        "homeBtn": "💬 Vai a {channel_name}",
        "homeUse": "Per fare una domanda, scrivimi in un canale (non in DM).",
        "dmHowTo": 'Per fare una domanda nel canale, menziona *@Wiki Assistant* (digita `@Wiki` e sceglilo dalla lista).',
        "dmIntro": 'Ciao! 👋 Rispondo in <#{channel}> — clicca il nome e scrivi la tua domanda lì.',
        "dmDisabled": "Ciao! 👋 Scrivimi in un canale, ti rispondo lì.",
        "fbTitle": "Feedback",
        "fbLabel": "Cosa manca o cosa non torna?",
        "fbSend": "Invia",
        "fbCancel": "Annulla",
        "fbLang": "🌍 Lingua",
        "fbClose": "🗑️ Chiudi",
        "fbShare": "📢 Condividi",
        "fbClosed": "🗑️ Conversazione chiusa.",
        "fbShared": "📢 Link condiviso nel canale.",
        "langTitle": "Lingua",
        "langLabel": "Scegli la lingua",
        "newChat": "🆕 *Nuova conversazione* — scrivi la tua domanda rispondendo in questo thread. Le altre conversazioni restano separate.",
        "newChatChannel": "Per una nuova conversazione qui, scrivimi in un nuovo messaggio (creo un thread).",
        "help": "📖 *Comandi*\n• `/wiki-new` — nuova conversazione\n• `/wiki-lang de` — lingua (it, en, fr, de, nl, auto)\n• `/wiki-news` — note di rilascio\n• `/wiki-help` — questo messaggio\n\n💡 Nei thread scrivi i comandi senza `/` (es. `wiki-lang it`, `wiki-news`).\n\n📂 Codice: <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
        "welcome": "👋 Ciao! Sono il *Wiki Assistant*: rispondo usando il manuale GolfSuite, cito sempre la pagina e ti mostro gli screenshot.\n\nScrivi una domanda qui, oppure menzionami in un canale.\n\n*Comandi*\n• `/wiki-new` — nuova conversazione\n• `/wiki-lang de` — lingua (it, en, fr, de, nl)\n• `/wiki-news` — note di rilascio\n\n📂 Codice: <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
    },
    "en": {
        "langSet": "✅ Language set: *{code}*",
        "langUsage": "Current language: *{current}*. Usage: `/wiki-lang it|en|fr|de|nl|auto`",
        "newsTitle": "📣 *Release notes*",
        "noNews": "No recent updates.",
        "thinking": "⏳ Preparing the answer…",
        "images": "🖼️ Screenshots from the wiki",
        "fbUp": "👍 Useful",
        "fbDown": "👎 Not useful",
        "fbThanks": "✅ Thanks for the feedback!",
        "onlyChannel": "Hi! 👋 Answers are here: <#{channel}> — click the name and ask your question there.",
        "newsPdfs": '📄 PDF: {names}',
        "newsWebsite": '🌐 Website updated ({n} pages)',
        "memberWelcome": '👋 Welcome <@{user}>! To ask a question here, type *@Wiki Assistant* + your question (type `@Wiki` and pick the assistant from the list).',
        "homeIntro": "Hi <@{user}>! 👋 I'm the *Wiki Assistant*: I answer from the GolfSuite manual, always cite the page and show the screenshots. I can also read images and files (PDF, Excel, Word, text).",
        "homeHow": "To ask a question, mention *@Wiki Assistant* in a channel — for example in {channel} or any channel where I'm present.",
        "homeBtn": "💬 Go to {channel_name}",
        "homeUse": "To ask a question, write to me in a channel (not in DMs).",
        "dmIntro": "Hi! 👋 I answer in <#{channel}> — click the name and ask your question there.",
        "dmHowTo": "To ask in the channel, mention *@Wiki Assistant* (type `@Wiki` and pick it from the list).",
        "dmDisabled": "Hi! 👋 Write to me in a channel, I'll answer there.",
        "fbTitle": "Feedback",
        "fbLabel": "What is missing or wrong?",
        "fbSend": "Send",
        "fbCancel": "Cancel",
        "fbLang": "🌍 Language",
        "fbClose": "🗑️ Close",
        "fbShare": "📢 Share",
        "fbClosed": "🗑️ Conversation closed.",
        "fbShared": "📢 Link shared in the channel.",
        "langTitle": "Language",
        "langLabel": "Choose the language",
        "newChat": "🆕 *New conversation* — ask your question by replying in this thread. Other conversations stay separate.",
        "newChatChannel": "For a new conversation here, mention me in a new message (I'll open a thread).",
        "help": "📖 *Commands*\n• `/wiki-new` — new conversation\n• `/wiki-lang de` — language (it, en, fr, de, nl, auto)\n• `/wiki-news` — release notes\n• `/wiki-help` — this message\n\n💡 In threads, type commands without `/` (e.g. `wiki-lang it`, `wiki-news`).\n\n📂 Code: <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
        "welcome": "👋 Hi! I'm the *Wiki Assistant*: I answer from the GolfSuite manual, always cite the page and show the screenshots.\n\nAsk a question here, or mention me in a channel.\n\n*Commands*\n• `/wiki-new` — new conversation\n• `/wiki-lang de` — language (it, en, fr, de, nl, auto)\n• `/wiki-news` — release notes\n\n📂 Code: <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
    },
    "fr": {
        "langSet": "✅ Langue définie : *{code}*",
        "langUsage": "Langue actuelle : *{current}*. Utilisation : `/wiki-lang it|en|fr|de|nl|auto`",
        "newsTitle": "📣 *Notes de version*",
        "noNews": "Aucune nouveauté récente.",
        "thinking": "⏳ Je prépare la réponse…",
        "images": "🖼️ Captures d'écran du wiki",
        "fbUp": "👍 Utile",
        "fbDown": "👎 Pas utile",
        "fbThanks": "✅ Merci pour votre retour !",
        "onlyChannel": "Bonjour ! 👋 Les réponses sont ici : <#{channel}> — cliquez sur le nom et posez votre question là-bas.",
        "newsPdfs": '📄 PDF : {names}',
        "newsWebsite": '🌐 Site web mis à jour ({n} pages)',
        "memberWelcome": "👋 Bienvenue <@{user}> ! Pour poser une question ici, écrivez *@Wiki Assistant* + votre question (tapez `@Wiki` et choisissez l'assistant).",
        "homeIntro": "Bonjour <@{user}> ! 👋 Je suis le *Wiki Assistant* : je réponds à partir du manuel GolfSuite, je cite toujours la page et j'affiche les captures. Je peux aussi lire des images et des fichiers (PDF, Excel, Word, texte).",
        "homeHow": "Pour poser une question, mentionnez *@Wiki Assistant* dans un canal — par exemple dans {channel} ou dans n'importe quel canal où je suis présent.",
        "homeBtn": "💬 Aller à {channel_name}",
        "homeUse": "Pour poser une question, écrivez-moi dans un canal (pas en DM).",
        "dmHowTo": 'Pour poser une question dans le canal, mentionnez *@Wiki Assistant* (tapez `@Wiki` et choisissez-le dans la liste).',
        "dmIntro": 'Bonjour ! 👋 Je réponds dans <#{channel}> — cliquez sur le nom et posez votre question là-bas.',
        "dmDisabled": "Bonjour ! 👋 Écrivez-moi dans un canal, je réponds là-bas.",
        "fbTitle": "Retour",
        "fbLabel": "Que manque-t-il ou que ne va pas ?",
        "fbSend": "Envoyer",
        "fbCancel": "Annuler",
        "fbLang": "🌍 Langue",
        "fbClose": "🗑️ Fermer",
        "fbShare": "📢 Partager",
        "fbClosed": "🗑️ Conversation fermée.",
        "fbShared": "📢 Lien partagé dans le canal.",
        "langTitle": "Langue",
        "langLabel": "Choisissez la langue",
        "newChat": "🆕 *Nouvelle conversation* — posez votre question en répondant dans ce fil. Les autres conversations restent séparées.",
        "newChatChannel": "Pour une nouvelle conversation ici, mentionnez-moi dans un nouveau message.",
        "help": "📖 *Commandes*\n• `/wiki-new` — nouvelle conversation\n• `/wiki-lang de` — langue (it, en, fr, de, nl, auto)\n• `/wiki-news` — notes de version\n• `/wiki-help` — ce message\n\n💡 Dans les fils, tapez les commandes sans `/` (ex. `wiki-lang it`, `wiki-news`).\n\n📂 Code : <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
        "welcome": "👋 Bonjour ! Je suis le *Wiki Assistant* : je réponds à partir du manuel GolfSuite, je cite toujours la page et j'affiche les captures.\n\nPosez votre question ici, ou mentionnez-moi dans un canal.\n\n*Commandes*\n• `/wiki-new` — nouvelle conversation\n• `/wiki-lang de` — langue (it, en, fr, de, nl)\n• `/wiki-news` — notes de version\n\n📂 Code : <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
    },
    "de": {
        "langSet": "✅ Sprache gesetzt: *{code}*",
        "langUsage": "Aktuelle Sprache: *{current}*. Verwendung: `/wiki-lang it|en|fr|de|nl|auto`",
        "newsTitle": "📣 *Versionshinweise*",
        "noNews": "Keine neuen Änderungen.",
        "thinking": "⏳ Antwort wird vorbereitet…",
        "images": "🖼️ Screenshots aus dem Wiki",
        "fbUp": "👍 Hilfreich",
        "fbDown": "👎 Nicht hilfreich",
        "fbThanks": "✅ Danke für dein Feedback!",
        "onlyChannel": "Hallo! 👋 Antworten gibt es hier: <#{channel}> — klick auf den Namen und stell deine Frage dort.",
        "newsPdfs": '📄 PDFs: {names}',
        "newsWebsite": '🌐 Website aktualisiert ({n} Seiten)',
        "memberWelcome": '👋 Willkommen <@{user}>! Um hier eine Frage zu stellen, schreibe *@Wiki Assistant* + deine Frage (tippe `@Wiki` und wähle den Assistenten).',
        "homeIntro": "Hallo <@{user}>! 👋 Ich bin der *Wiki Assistant*: ich antworte aus dem GolfSuite-Handbuch, zitiere immer die Seite und zeige die Screenshots. Ich kann auch Bilder und Dateien lesen (PDF, Excel, Word, Text).",
        "homeHow": "Um eine Frage zu stellen, erwähne *@Wiki Assistant* in einem Kanal — zum Beispiel in {channel} oder in jedem Kanal, in dem ich präsent bin.",
        "homeBtn": "💬 Zu {channel_name}",
        "homeUse": "Um eine Frage zu stellen, schreib mir in einem Kanal (nicht per DM).",
        "dmHowTo": 'Um im Kanal zu fragen, erwähne *@Wiki Assistant* (tippe `@Wiki` und wähle ihn aus der Liste).',
        "dmIntro": 'Hallo! 👋 Ich antworte in <#{channel}> — klick auf den Namen und stell deine Frage dort.',
        "dmDisabled": "Hallo! 👋 Schreib mir in einem Kanal, ich antworte dort.",
        "fbTitle": "Feedback",
        "fbLabel": "Was fehlt oder stimmt nicht?",
        "fbSend": "Senden",
        "fbCancel": "Abbrechen",
        "fbLang": "🌍 Sprache",
        "fbClose": "🗑️ Schließen",
        "fbShare": "📢 Teilen",
        "fbClosed": "🗑️ Unterhaltung geschlossen.",
        "fbShared": "📢 Link im Kanal geteilt.",
        "langTitle": "Sprache",
        "langLabel": "Sprache wählen",
        "newChat": "🆕 *Neue Unterhaltung* — stelle deine Frage als Antwort in diesem Thread. Die anderen Unterhaltungen bleiben getrennt.",
        "newChatChannel": "Für eine neue Unterhaltung hier: erwähne mich in einer neuen Nachricht.",
        "help": "📖 *Befehle*\n• `/wiki-new` — neue Unterhaltung\n• `/wiki-lang de` — Sprache (it, en, fr, de, nl, auto)\n• `/wiki-news` — Versionshinweise\n• `/wiki-help` — diese Nachricht\n\n💡 In Threads Befehle ohne `/` schreiben (z. B. `wiki-lang it`, `wiki-news`).\n\n📂 Code: <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
        "welcome": "👋 Hallo! Ich bin der *Wiki Assistant*: ich antworte aus dem GolfSuite-Handbuch, zitiere immer die Seite und zeige die Screenshots.\n\nStelle deine Frage hier oder erwähne mich in einem Kanal.\n\n*Befehle*\n• `/wiki-new` — neue Unterhaltung\n• `/wiki-lang de` — Sprache (it, en, fr, de, nl)\n• `/wiki-news` — Versionshinweise\n\n📂 Code: <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
    },
    "nl": {
        "langSet": "✅ Taal ingesteld: *{code}*",
        "langUsage": "Huidige taal: *{current}*. Gebruik: `/wiki-lang it|en|fr|de|nl|auto`",
        "newsTitle": "📣 *Releaseopmerkingen*",
        "noNews": "Geen recente wijzigingen.",
        "thinking": "⏳ Antwoord wordt voorbereid…",
        "images": "🖼️ Screenshots uit de wiki",
        "fbUp": "👍 Nuttig",
        "fbDown": "👎 Niet nuttig",
        "fbThanks": "✅ Bedankt voor je feedback!",
        "onlyChannel": "Hoi! 👋 Antwoorden staan hier: <#{channel}> — klik op de naam en stel je vraag daar.",
        "newsPdfs": "📄 PDF's: {names}",
        "newsWebsite": "🌐 Website bijgewerkt ({n} pagina's)",
        "memberWelcome": '👋 Welkom <@{user}>! Om hier een vraag te stellen, typ *@Wiki Assistant* + je vraag (typ `@Wiki` en kies de assistent).',
        "homeIntro": "Hoi <@{user}>! 👋 Ik ben de *Wiki Assistant*: ik antwoord uit de GolfSuite-handleiding, citeer altijd de pagina en toon de screenshots. Ik kan ook afbeeldingen en bestanden lezen (PDF, Excel, Word, tekst).",
        "homeHow": "Om een vraag te stellen, noem *@Wiki Assistant* in een kanaal — bijvoorbeeld in {channel} of in elk kanaal waar ik aanwezig ben.",
        "homeBtn": "💬 Ga naar {channel_name}",
        "homeUse": "Om een vraag te stellen, schrijf me in een kanaal (niet in DM).",
        "dmHowTo": 'Om in het kanaal te vragen, noem *@Wiki Assistant* (typ `@Wiki` en kies hem uit de lijst).',
        "dmIntro": 'Hoi! 👋 Ik antwoord in <#{channel}> — klik op de naam en stel je vraag daar.',
        "dmDisabled": "Hoi! 👋 Schrijf me in een kanaal, ik antwoord daar.",
        "fbTitle": "Feedback",
        "fbLabel": "Wat ontbreekt of klopt niet?",
        "fbSend": "Verstuur",
        "fbCancel": "Annuleren",
        "fbLang": "🌍 Taal",
        "fbClose": "🗑️ Sluiten",
        "fbShare": "📢 Delen",
        "fbClosed": "🗑️ Gesprek gesloten.",
        "fbShared": "📢 Link gedeeld in het kanaal.",
        "langTitle": "Taal",
        "langLabel": "Kies de taal",
        "newChat": "🆕 *Nieuw gesprek* — stel je vraag door in deze thread te antwoorden. Andere gesprekken blijven gescheiden.",
        "newChatChannel": "Voor een nieuw gesprek hier: noem mij in een nieuw bericht.",
        "help": "📖 *Commando's*\n• `/wiki-new` — nieuw gesprek\n• `/wiki-lang de` — taal (it, en, fr, de, nl, auto)\n• `/wiki-news` — releaseopmerkingen\n• `/wiki-help` — dit bericht\n\n💡 Typ in threads commando's zonder `/` (bijv. `wiki-lang it`, `wiki-news`).\n\n📂 Code: <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
        "welcome": "👋 Hoi! Ik ben de *Wiki Assistant*: ik antwoord uit de GolfSuite-handleiding, citeer altijd de pagina en toon de screenshots.\n\nStel je vraag hier, of noem mij in een kanaal.\n\n*Commando's*\n• `/wiki-new` — nieuw gesprek\n• `/wiki-lang de` — taal (it, en, fr, de, nl)\n• `/wiki-news` — releaseopmerkingen\n\n📂 Code: <https://github.com/henry8913/Wiki_Assistant_for_Nexxchange|GitHub>",
    },
}


def _prefs_table(conn) -> str:
    schema = conn.execute(
        text(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE table_name = 'wiki_feedback' LIMIT 1"
        )
    ).scalar() or "public"
    return f'"{schema}"."wiki_slack_users"'


def _ensure_prefs() -> None:
    global _prefs_ready
    if _prefs_ready:
        return
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _prefs_table(conn)
            conn.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {name} ("
                    f"user_id VARCHAR(32) PRIMARY KEY, lang VARCHAR(8), "
                    f"updated_at DOUBLE PRECISION, gen INTEGER DEFAULT 0, "
                    f"welcomed INTEGER DEFAULT 0)"
                )
            )
            conn.execute(
                text(f"ALTER TABLE {name} ADD COLUMN IF NOT EXISTS gen INTEGER DEFAULT 0")
            )
            conn.execute(
                text(f"ALTER TABLE {name} ADD COLUMN IF NOT EXISTS welcomed INTEGER DEFAULT 0")
            )
            conn.commit()
        _prefs_ready = True
    except Exception as exc:
        print(f"[slack] preferenze: {exc}", flush=True)
    finally:
        engine.dispose()


def get_pref(user_id: str) -> str:
    if not user_id:
        return ""
    _ensure_prefs()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _prefs_table(conn)
            row = conn.execute(
                text(f"SELECT lang FROM {name} WHERE user_id = :u"), {"u": user_id}
            ).fetchone()
            return (row[0] or "") if row else ""
    except Exception:
        return ""
    finally:
        engine.dispose()


def _slack_table(conn, name: str) -> str:
    schema = conn.execute(
        text(
            "SELECT table_schema FROM information_schema.tables "
            "WHERE table_name = 'wiki_feedback' LIMIT 1"
        )
    ).scalar() or "public"
    return f'"{schema}"."{name}"'


_msgs_ready = False


def _ensure_messages() -> None:
    global _msgs_ready
    if _msgs_ready:
        return
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            messages = _slack_table(conn, "wiki_slack_messages")
            votes = _slack_table(conn, "wiki_slack_votes")
            conn.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {messages} ("
                    f"channel VARCHAR(32), ts VARCHAR(32), question TEXT, "
                    f"answer TEXT, language VARCHAR(8), user_id VARCHAR(32), "
                    f"created_at DOUBLE PRECISION, ts_list TEXT, PRIMARY KEY (channel, ts))"
                )
            )
            conn.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {votes} ("
                    f"channel VARCHAR(32), ts VARCHAR(32), user_id VARCHAR(32), "
                    f"PRIMARY KEY (channel, ts, user_id))"
                )
            )
            conn.execute(
                text(f"ALTER TABLE {messages} ADD COLUMN IF NOT EXISTS ts_list TEXT")
            )
            threads = _slack_table(conn, "wiki_slack_threads")
            conn.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {threads} ("
                    f"channel VARCHAR(32), thread_ts VARCHAR(32), "
                    f"PRIMARY KEY (channel, thread_ts))"
                )
            )
            conn.commit()
        _msgs_ready = True
    except Exception as exc:
        print(f"[slack] tabelle feedback: {exc}", flush=True)
    finally:
        engine.dispose()


def record_message(channel: str, ts: str, question: str, answer: str, language: str, user_id: str, ts_list: list[str] | None = None) -> None:
    if not (channel and ts):
        return
    _ensure_messages()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _slack_table(conn, "wiki_slack_messages")
            conn.execute(
                text(
                    f"INSERT INTO {name} (channel, ts, question, answer, language, user_id, created_at, ts_list) "
                    f"VALUES (:c, :t, :q, :a, :l, :u, :ts, :list) "
                    f"ON CONFLICT (channel, ts) DO UPDATE SET ts_list = :list"
                ),
                {"c": channel, "t": ts, "q": question[:4000], "a": answer[:8000], "l": language[:8], "u": user_id[:32], "ts": time.time(), "list": json.dumps(ts_list or [])},
            )
            conn.commit()
    except Exception as exc:
        print(f"[slack] salvataggio messaggio: {exc}", flush=True)
    finally:
        engine.dispose()


def find_message(channel: str, ts: str) -> dict | None:
    _ensure_messages()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _slack_table(conn, "wiki_slack_messages")
            row = conn.execute(
                text(f"SELECT question, answer, language, user_id, ts_list FROM {name} WHERE channel = :c AND ts = :t"),
                {"c": channel, "t": ts},
            ).fetchone()
            if not row:
                return None
            try:
                ts_list = json.loads(row[4] or "[]")
            except Exception:
                ts_list = []
            return {"question": row[0], "answer": row[1], "language": row[2], "user_id": row[3], "ts_list": ts_list}
    except Exception:
        return None
    finally:
        engine.dispose()


def register_thread(channel: str, thread_ts: str) -> None:
    if not (channel and thread_ts):
        return
    _ensure_messages()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _slack_table(conn, "wiki_slack_threads")
            conn.execute(
                text(f"INSERT INTO {name} (channel, thread_ts) VALUES (:c, :t) ON CONFLICT DO NOTHING"),
                {"c": channel, "t": thread_ts},
            )
            conn.commit()
    except Exception:
        pass
    finally:
        engine.dispose()


def is_our_thread(channel: str, thread_ts: str) -> bool:
    if not (channel and thread_ts):
        return False
    _ensure_messages()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _slack_table(conn, "wiki_slack_threads")
            row = conn.execute(
                text(f"SELECT 1 FROM {name} WHERE channel = :c AND thread_ts = :t"),
                {"c": channel, "t": thread_ts},
            ).fetchone()
            return bool(row)
    except Exception:
        return False
    finally:
        engine.dispose()


def register_vote(channel: str, ts: str, user_id: str) -> bool:
    """True se e' il primo voto di questo utente su questo messaggio."""
    _ensure_messages()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _slack_table(conn, "wiki_slack_votes")
            exists = conn.execute(
                text(f"SELECT 1 FROM {name} WHERE channel = :c AND ts = :t AND user_id = :u"),
                {"c": channel, "t": ts, "u": user_id},
            ).fetchone()
            if exists:
                return False
            conn.execute(
                text(f"INSERT INTO {name} (channel, ts, user_id) VALUES (:c, :t, :u)"),
                {"c": channel, "t": ts, "u": user_id},
            )
            conn.commit()
            return True
    except Exception as exc:
        print(f"[slack] voto: {exc}", flush=True)
        return False
    finally:
        engine.dispose()


def is_welcomed(user_id: str) -> bool:
    if not user_id:
        return True
    _ensure_prefs()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _prefs_table(conn)
            row = conn.execute(
                text(f"SELECT welcomed FROM {name} WHERE user_id = :u"), {"u": user_id}
            ).fetchone()
            return bool(row and row[0])
    except Exception:
        return True
    finally:
        engine.dispose()


def mark_welcomed(user_id: str) -> None:
    if not user_id:
        return
    _ensure_prefs()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _prefs_table(conn)
            conn.execute(
                text(
                    f"INSERT INTO {name} (user_id, lang, updated_at, gen, welcomed) "
                    f"VALUES (:u, '', :t, 0, 1) "
                    f"ON CONFLICT (user_id) DO UPDATE SET welcomed = 1"
                ),
                {"u": user_id, "t": time.time()},
            )
            conn.commit()
    except Exception as exc:
        print(f"[slack] benvenuto: {exc}", flush=True)
    finally:
        engine.dispose()


def get_gen(user_id: str) -> int:
    if not user_id:
        return 0
    _ensure_prefs()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _prefs_table(conn)
            row = conn.execute(
                text(f"SELECT gen FROM {name} WHERE user_id = :u"), {"u": user_id}
            ).fetchone()
            return int(row[0] or 0) if row else 0
    except Exception:
        return 0
    finally:
        engine.dispose()


def bump_gen(user_id: str) -> int:
    if not user_id:
        return 0
    _ensure_prefs()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _prefs_table(conn)
            conn.execute(
                text(
                    f"INSERT INTO {name} (user_id, lang, updated_at, gen) "
                    f"VALUES (:u, '', :t, 1) "
                    f"ON CONFLICT (user_id) DO UPDATE SET "
                    f"gen = COALESCE({name}.gen, 0) + 1, updated_at = :t"
                ),
                {"u": user_id, "t": time.time()},
            )
            conn.commit()
            row = conn.execute(
                text(f"SELECT gen FROM {name} WHERE user_id = :u"), {"u": user_id}
            ).fetchone()
            return int(row[0] or 0) if row else 0
    except Exception as exc:
        print(f"[slack] nuova conversazione: {exc}", flush=True)
        return 0
    finally:
        engine.dispose()


def set_pref(user_id: str, lang: str) -> None:
    if not user_id:
        return
    _ensure_prefs()
    engine = create_engine(DATABASE_URL)
    try:
        with engine.connect() as conn:
            name = _prefs_table(conn)
            conn.execute(
                text(
                    f"INSERT INTO {name} (user_id, lang, updated_at) "
                    f"VALUES (:u, :l, :t) "
                    f"ON CONFLICT (user_id) DO UPDATE SET lang = :l, updated_at = :t"
                ),
                {"u": user_id, "l": lang, "t": time.time()},
            )
            conn.commit()
    except Exception as exc:
        print(f"[slack] salvataggio lingua: {exc}", flush=True)
    finally:
        engine.dispose()


_IMG_RE = re.compile(
    r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^\"']*[\"'])?\s*\)"
)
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
        if data.get("error") == "invalid_blocks":
            print(f"[slack] blocks: {json.dumps(payload.get('blocks'), ensure_ascii=False)[:1200]}", flush=True)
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


async def _get_api(method: str, **params) -> dict:
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.get(
                f"{API}/{method}",
                headers={"Authorization": f"Bearer {SLACK_BOT_TOKEN}"},
                params=params,
            )
            return response.json()
    except Exception as exc:
        print(f"[slack] {method}: {exc}", flush=True)
        return {"ok": False, "error": "http"}


_LANG_HINTS = {
    "it": {"il", "lo", "la", "gli", "che", "come", "per", "con", "una", "uno", "sono",
           "questo", "cosa", "posso", "devo", "dove", "quando", "perché", "grazie",
           "ciao", "anche", "più", "senza", "fare", "creare", "impostare", "buongiorno",
           "buonasera", "salve", "scusa", "aiuto", "domanda", "funziona", "serve",
           "voglio", "vorrei", "ho", "mi", "ti", "per favore", "prego"},
    "en": {"the", "how", "what", "with", "this", "that", "can", "do", "does", "where",
           "when", "why", "thanks", "hello", "please", "need", "want", "make", "create",
           "set", "up", "and", "for", "hi", "hey", "good", "morning", "afternoon",
           "evening", "help", "question", "work", "works", "would", "like", "i", "my"},
    "fr": {"le", "la", "les", "des", "une", "un", "comment", "pour", "avec", "que",
           "qui", "quoi", "merci", "bonjour", "je", "vous", "nous", "créer", "faire",
           "et", "dans", "bonsoir", "salut", "svp", "plaît", "aide", "question",
           "fonctionne", "veux", "voudrais", "pourquoi", "où", "mon", "ma", "mes"},
    "de": {"der", "die", "das", "und", "wie", "was", "mit", "für", "ein", "eine", "ich",
           "sie", "wir", "danke", "hallo", "erstellen", "kann", "muss", "nicht", "auf",
           "guten", "morgen", "tag", "abend", "nacht", "bitte", "hilfe", "frage",
           "funktioniert", "geht", "warum", "wo", "wann", "wer", "mein", "meine", "ist"},
    "nl": {"de", "het", "een", "en", "hoe", "wat", "met", "voor", "ik", "wij", "dank",
           "maken", "kan", "moet", "niet", "van", "hoi", "goedemorgen",
           "middag", "avond", "nacht", "bedankt", "alsjeblieft", "help", "vraag",
           "werkt", "waarom", "waar", "wanneer", "wie", "mijn", "jij", "zijn"},
}


def detect_language(text: str) -> str:
    """Lingua probabile del messaggio; "" se non e' chiaro."""
    words = re.findall(r"[a-zàèéìòùäöüßç]+", (text or "").lower())
    if not words:
        return ""
    scores = {
        lang: sum(1 for word in words if word in hints)
        for lang, hints in _LANG_HINTS.items()
    }
    best = max(scores, key=scores.get)
    return best if scores[best] >= 1 and list(scores.values()).count(scores[best]) == 1 else ""


async def _user_lang(user_id: str) -> str:
    """Lingua dell'utente Slack (it/en/fr/de/nl), se disponibile."""
    if not user_id:
        return ""
    if user_id in _lang_cache:
        return _lang_cache[user_id]
    pref = get_pref(user_id)
    if pref in SUPPORTED_LANGS:
        _lang_cache[user_id] = pref
        return pref
    data = await _get_api("users.info", user=user_id)
    locale = ((data.get("user") or {}).get("locale") or "")[:2].lower()
    lang = locale if locale in SUPPORTED_LANGS else ""
    _lang_cache[user_id] = lang
    return lang


# ---------------------------------------------------------------------------
# Formattazione: markdown -> Slack mrkdwn
# ---------------------------------------------------------------------------
def absolute_url(url: str) -> str:
    """Il modello a volte scrive /wiki-images/... : Slack vuole l'URL completo."""
    url = (url or "").replace("&amp;", "&").strip().rstrip(".,;:*")
    # Il modello a volte antepone l'host di Confluence: l'immagine va servita
    # sempre dal nostro dominio, altrimenti Slack rifiuta il blocco.
    if "/wiki-images/" in url:
        path = url[url.index("/wiki-images/"):]
        return PUBLIC_BASE_URL.rstrip("/") + path
    if url.startswith("http://") or url.startswith("https://"):
        return url
    if url.startswith("//"):
        host = url[2:].split("/")[0]
        if "." in host:  # //host/path -> protocollo relativo
            return "https:" + url
        return PUBLIC_BASE_URL.rstrip("/") + "/" + url.lstrip("/")
    if url.startswith("/"):
        return PUBLIC_BASE_URL.rstrip("/") + url
    return ""


def clean_text(markdown: str) -> str:
    """Markdown -> mrkdwn di Slack (senza immagini)."""
    text = markdown or ""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*$", "", text)
    text = re.sub(r"!\[[^\]]*$", "", text)
    text = _LINK_RE.sub(lambda m: f"<{m.group(2)}|{m.group(1)}>", text)
    text = re.sub(r"\*\*([^*\n]+)\*\*", r"*\1*", text)
    text = re.sub(r"(?m)^#{1,6}\s*(.+)$", r"*\1*", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text


def plain_markdown(markdown: str) -> str:
    """Markdown senza immagini, pronto per un blocco markdown di Slack."""
    text = markdown or ""
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*$", "", text)
    text = re.sub(r"!\[[^\]]*$", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def parse_segments(markdown: str) -> list[dict]:
    """Risposta in segmenti ordinati: testo e immagini, come nel live."""
    source = markdown or ""
    segments: list[dict] = []
    last = 0
    images = 0
    for match in _IMG_RE.finditer(source):
        before = plain_markdown(source[last:match.start()])
        if before:
            segments.append({"type": "text", "text": before})
        url = absolute_url(match.group(2))
        if url and images < MAX_IMAGES:
            images += 1
            segments.append(
                {"type": "image", "url": url, "alt": clean_alt(match.group(1))}
            )
        last = match.end()
    tail = plain_markdown(source[last:])
    if tail:
        segments.append({"type": "text", "text": tail})
    return segments


def format_for_slack(markdown: str) -> tuple[str, list[dict]]:
    text = markdown or ""
    images: list[dict] = []

    def grab(match):
        url = absolute_url(match.group(2))
        if url and len(images) < MAX_IMAGES:
            images.append(
                {
                    "url": url,
                    "alt": (match.group(1) or "screenshot")[:1900],
                }
            )
        return ""

    text = _IMG_RE.sub(grab, text)
    return clean_text(text), images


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


def clean_alt(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "screenshot")).strip()[:1900] or "screenshot"


def images_from_references(references) -> list[dict]:
    """Immagini delle pagine recuperate, se il modello non le ha citate."""
    found: list[dict] = []
    seen: set[str] = set()

    def walk(node):
        if isinstance(node, dict):
            images = node.get("images")
            if isinstance(images, list):
                for item in images:
                    if not isinstance(item, dict):
                        continue
                    url = absolute_url(str(item.get("url") or ""))
                    if url and url not in seen:
                        seen.add(url)
                        found.append(
                            {"url": url, "alt": clean_alt(str(item.get("description") or ""))}
                        )
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(references)
    return found[:MAX_IMAGES]


def section_blocks(text: str, limit: int = 11000) -> list[dict]:
    """Blocchi markdown: Slack li mostra interi (le section troncano)."""
    blocks = []
    for chunk in split_text(text, limit):
        if chunk.strip():
            blocks.append({"type": "markdown", "text": chunk})
    return blocks


def interleaved_messages(segments: list[dict]) -> list[dict]:
    """Messaggi Block Kit con immagini nel punto esatto della risposta."""
    messages: list[dict] = []
    blocks: list[dict] = []
    text_parts: list[str] = []

    for segment in segments:
        if segment["type"] == "image":
            blocks.append(
                {
                    "type": "image",
                    "image_url": segment["url"],
                    "alt_text": clean_alt(segment.get("alt") or ""),
                }
            )
        else:
            for block in section_blocks(segment["text"]):
                blocks.append(block)
                text_parts.append(block["text"])
        if len(blocks) >= 45:
            messages.append({"blocks": blocks, "text": "\n\n".join(text_parts)[:3500]})
            blocks, text_parts = [], []

    if blocks:
        messages.append({"blocks": blocks, "text": "\n\n".join(text_parts)[:3500]})
    return messages


def image_blocks(images: list[dict]) -> list[dict] | None:
    if not images:
        return None
    return [
        {
            "type": "image",
            "image_url": image["url"],
            "alt_text": clean_alt(image.get("alt") or ""),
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
    user_id: str = "",
    is_dm: bool = False,
    images: list | None = None,
) -> None:
    placeholder = await _post(channel, _text(lang or "en", "thinking"), thread_ts)
    ts = placeholder.get("ts") or ""

    try:
        run = await get_agent().arun(
            question,
            session_id=session_id,
            dependencies={"language": lang} if lang else None,
            images=images or None,
        )
        content = (getattr(run, "content", "") or "").strip()
    except Exception as exc:
        print(f"[slack] agente: {exc}", flush=True)
        if ts:
            await _update(channel, ts, "⚠️ Qualcosa è andato storto. Riprova tra poco.")
        return

    if not content:
        content = "Non ho trovato una risposta utile nel wiki."

    segments = parse_segments(content)

    # Se il modello non ha messo immagini, uso quelle delle pagine recuperate
    # (finiscono in fondo, non c'e' un punto migliore dove metterle).
    if not any(seg["type"] == "image" for seg in segments):
        for image in images_from_references(getattr(run, "references", None)):
            segments.append({"type": "image", "url": image["url"], "alt": image["alt"]})

    # Blocchi in ordine: testo, immagine, testo... come nella chat web.
    messages = interleaved_messages(segments)
    if messages:
        elements = [
            {
                "type": "button",
                "action_id": "fb_up",
                "text": {"type": "plain_text", "text": _text(lang, "fbUp")},
                "value": "up",
            },
            {
                "type": "button",
                "action_id": "fb_down",
                "text": {"type": "plain_text", "text": _text(lang, "fbDown")},
                "value": "down",
            },
            {
                "type": "button",
                "action_id": "lang_open",
                "text": {"type": "plain_text", "text": _text(lang, "fbLang")},
                "value": "lang",
            },
            {
                "type": "button",
                "action_id": "close_thread",
                "text": {"type": "plain_text", "text": _text(lang, "fbClose")},
                "value": "close",
                "style": "danger",
            },
        ]
        if not is_dm:
            elements.append(
                {
                    "type": "button",
                    "action_id": "share_thread",
                    "text": {"type": "plain_text", "text": _text(lang, "fbShare")},
                    "value": "share",
                }
            )
        messages[-1]["blocks"].append(
            {"type": "actions", "block_id": "feedback", "elements": elements}
        )

    last_ts = ""
    posted_list: list[str] = []
    for index, message in enumerate(messages):
        if index == 0 and ts:
            result = await _update(channel, ts, message["text"], message["blocks"])
            if result.get("ok"):
                last_ts = ts
                posted_list.append(ts)
            else:
                # Se l'aggiornamento fallisce, il placeholder resterebbe
                # "Cerco nel wiki...": pubblico la risposta e lo cancello.
                posted = await _post(channel, message["text"], thread_ts, message["blocks"])
                last_ts = posted.get("ts") or ""
                if last_ts:
                    posted_list.append(last_ts)
                await _api("chat.delete", channel=channel, ts=ts)
        else:
            posted = await _post(channel, message["text"], thread_ts, message["blocks"])
            last_ts = posted.get("ts") or last_ts
            if posted.get("ts"):
                posted_list.append(posted["ts"])

    if last_ts:
        record_message(channel, last_ts, question, content, lang, user_id, posted_list)


# ---------------------------------------------------------------------------
# App Home (scheda "Home" dell'app in Slack)
# ---------------------------------------------------------------------------
async def _publish_home(user_id: str) -> None:
    """Pubblica la scheda Home dell'app: istruzioni, comandi e pulsante al canale."""
    lang = get_pref(user_id) or await _user_lang(user_id) or "en"
    home_name = ""
    if SLACK_HOME_CHANNEL:
        data = await _get_api("conversations.info", channel=SLACK_HOME_CHANNEL)
        home_name = ((data.get("channel") or {}).get("name") or "")
    channel_mention = f"<#{SLACK_HOME_CHANNEL}>" if SLACK_HOME_CHANNEL else ""
    channel_name = f"#{home_name}" if home_name else "channel"
    blocks = [
        {"type": "header", "text": {"type": "plain_text", "text": "🌿 Wiki Assistant", "emoji": True}},
        {
            "type": "section",
            "text": {"type": "mrkdwn", "text": _text(lang, "homeIntro", user=user_id)},
        },
    ]
    if channel_mention:
        blocks.append({
            "type": "section",
            "text": {"type": "mrkdwn", "text": _text(lang, "homeHow", channel=channel_mention)},
        })
    if CHAT_URL and CHAT_URL.startswith("http"):
        blocks.append({
            "type": "actions",
            "elements": [{
                "type": "button",
                "text": {"type": "plain_text", "text": _text(lang, "homeBtn", channel_name=channel_name), "emoji": True},
                "url": CHAT_URL,
                "style": "primary",
                "action_id": "home_go_channel",
            }],
        })
    blocks.append({"type": "divider"})
    blocks.append({
        "type": "section",
        "text": {"type": "mrkdwn", "text": _text(lang, "help")},
    })
    await _api(
        "views.publish",
        user_id=user_id,
        view=json.dumps({"type": "home", "blocks": blocks}),
    )


# ---------------------------------------------------------------------------
# Comandi scritti come messaggio (dentro i thread Slack non accetta "/comando")
# ---------------------------------------------------------------------------
_CMD_RE = re.compile(r"^\s*/?(wiki-[a-zàèéìòù]+)(?:\s+(.*))?$", re.IGNORECASE)


async def _handle_text_command(
    text: str, channel: str, thread_ts: str | None, user: str, lang: str
) -> bool:
    """Esegue un comando scritto come messaggio (es. `wiki-lang it`).

    Nessun effetto se il testo non è un comando (ritorna False). I comandi
    nativi con `/` non funzionano nei thread: qui accettiamo anche senza slash.
    """
    match = _CMD_RE.match(text or "")
    if not match:
        return False
    name = match.group(1).lower()
    arg = (match.group(2) or "").strip().lower()
    lang = lang or "en"

    if name in ("wiki-lang", "wiki-lingua"):
        if arg == "auto":
            set_pref(user, "")
            _lang_cache.pop(user, None)
            await _post(channel, _text(lang, "langSet", code="AUTO"), thread_ts)
        else:
            code = arg[:2]
            if code in SUPPORTED_LANGS:
                set_pref(user, code)
                _lang_cache.pop(user, None)
                await _post(channel, _text(code, "langSet", code=code.upper()), thread_ts)
            else:
                current = (get_pref(user) or "auto").upper()
                await _post(channel, _text(lang, "langUsage", current=current), thread_ts)
        return True

    if name in ("wiki-help", "wiki-aiuto"):
        await _post(channel, _text("en", "help"), thread_ts)
        return True

    if name in ("wiki-new", "wiki-nuova"):
        await _post(channel, _text(lang, "newChatChannel"), thread_ts)
        return True

    if name in ("wiki-news", "wiki-novita"):
        from wiki_assistant.slack_news import build_box, real_releases

        releases = real_releases(100)
        if not releases:
            await _post(channel, _text(lang, "noNews"), thread_ts)
            return True
        box_text, blocks = build_box(lang, releases, str(releases[0].get("ts") or ""))
        await _post(channel, box_text, thread_ts, blocks)
        return True

    return False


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

    # Se e' configurato un canale dedicato, l'assistente risponde solo li'.
    # Altrove (DM o altri canali) manda un messaggio che indirizza al canale,
    # cosi' nessuno pensa che non funzioni.
    if SLACK_ALLOWED_CHANNEL and channel != SLACK_ALLOWED_CHANNEL:
        if kind == "app_mention":
            lang = detect_language(event.get("text") or "") or "en"
            await _post(
                channel,
                _text(lang, "onlyChannel", channel=SLACK_ALLOWED_CHANNEL),
                event.get("thread_ts") or event.get("ts"),
            )
        elif kind == "message" and event.get("channel_type") == "im":
            now = time.time()
            if now - _guided_at.get(user, 0) > 3600:
                _guided_at[user] = now
                detected = detect_language(event.get("text") or "")
                if detected:
                    _last_lang[user] = detected
                lang = detected or _last_lang.get(user) or "en"
                target = SLACK_HOME_CHANNEL or SLACK_ALLOWED_CHANNEL
                text = (
                    _text(lang, "onlyChannel", channel=target)
                    if target
                    else _text(lang, "dmDisabled")
                )
                await _post(channel, text)
        return

    # DM disattivati (default): l'assistente risponde solo nei canali.
    if kind == "member_joined_channel":
        # Benvenuto in QUALSIASI canale dove il bot e' presente, a chi entra.
        print(f"[slack] member_joined_channel user={user} channel={channel}", flush=True)
        if user == _bot_user_id:
            return
        lang = get_pref(user) or await _user_lang(user) or "en"
        # Stesso messaggio della scheda Home dell'app: piu' chiaro per chi entra.
        text = _text(lang, "homeIntro", user=user)
        if SLACK_HOME_CHANNEL:
            text += "\n\n" + _text(lang, "homeHow", channel=f"<#{SLACK_HOME_CHANNEL}>")
        text += "\n\n" + _text(lang, "help")
        await _post(channel, text)
        return

    if not SLACK_DM_ENABLED:
        if kind == "message" and event.get("channel_type") == "im":
            detected = detect_language(event.get("text") or "")
            if detected:
                _last_lang[user] = detected
            lang = (
                get_pref(user)
                or detected
                or _last_lang.get(user)
                or await _user_lang(user)
                or "en"
            )
            intro = (
                _text(lang, "dmIntro", channel=SLACK_HOME_CHANNEL)
                if SLACK_HOME_CHANNEL
                else _text(lang, "dmDisabled")
            )
            text = intro + "\n\n" + _text(lang, "dmHowTo") + "\n\n" + _text(lang, "help")
            await _post(channel, text)
            return
        if kind == "app_home_opened":
            if event.get("tab", "home") == "home":
                await _publish_home(user)
            return
    is_dm = False
    if kind == "app_mention":
        text = _MENTION_RE.sub("", event.get("text") or "").strip()
        thread = event.get("thread_ts") or event.get("ts")
        cmd_lang = get_pref(user) or _last_lang.get(user) or await _user_lang(user) or "en"
        if await _handle_text_command(text, channel, thread, user, cmd_lang):
            return
        session = f"slack:{channel}:{thread}"
        register_thread(channel, thread)
    elif kind == "message" and event.get("channel_type") in ("channel", "group"):
        # Dentro un nostro thread si puo' continuare senza menzionare il bot.
        thread = event.get("thread_ts") or ""
        if not thread or not is_our_thread(channel, thread):
            return
        text = (event.get("text") or "").strip()
        if _bot_user_id and f"<@{_bot_user_id}>" in text:
            return  # lo gestisce app_mention
        # Comandi scritti nel thread (es. `wiki-lang it`): senza "/" perche'
        # Slack non accetta gli slash command dentro le conversazioni.
        cmd_lang = get_pref(user) or _last_lang.get(user) or await _user_lang(user) or "en"
        if await _handle_text_command(text, channel, thread, user, cmd_lang):
            return
        session = f"slack:{channel}:{thread}"
    elif kind == "app_home_opened":
        if event.get("tab") != "messages" or is_welcomed(user):
            return
        mark_welcomed(user)
        await _post(channel, _text(await _user_lang(user), "welcome"))
        return
    elif kind == "message" and event.get("channel_type") == "im":
        text = (event.get("text") or "").strip()
        is_dm = True
        # Un messaggio "fuori thread" apre una nuova conversazione; le risposte
        # nel thread continuano quella conversazione (una sessione per thread).
        thread = event.get("thread_ts") or event.get("ts")
        session = f"slack:im:{user}:{thread}"
    else:
        return

    # Allegati: immagini -> vision, PDF/Excel/Word/testo -> note nel prompt
    images: list = []
    try:
        from wiki_assistant.slack_attachments import collect as _collect_files

        images, notes = await _collect_files(event)
        if notes:
            text = (text + "\n\n" + "\n\n".join(notes)).strip()
    except Exception as exc:
        print(f"[slack] allegati: {exc}", flush=True)

    if not text:
        text = (
            "Guarda l'allegato e aiutami."
            if images
            else "Ciao! Fammi una domanda sul manuale GolfSuite."
        )

    detected = detect_language(text)
    if detected:
        _last_lang[user] = detected
    lang = (
        get_pref(user)
        or detected
        or _last_lang.get(user)
        or await _user_lang(user)
        or "en"
    )
    await answer_and_post(text, channel, thread, session, lang, user, is_dm, images)


def _text(lang: str, key: str, **values) -> str:
    bundle = TEXTS.get(lang or "en") or TEXTS["en"]
    return bundle[key].format(**values)


async def _handle_slash(payload: dict) -> None:
    """Comandi nativi: /wiki-novita e /wiki-lingua."""
    command = (payload.get("command") or "").split("@")[0].strip().lower()
    arg = (payload.get("text") or "").strip().lower()
    user = payload.get("user_id") or ""
    channel = payload.get("channel_id") or ""
    if SLACK_ALLOWED_CHANNEL and channel != SLACK_ALLOWED_CHANNEL:
        url = payload.get("response_url") or ""
        if url:
            try:
                async with httpx.AsyncClient(timeout=10) as client:
                    await client.post(
                        url,
                        json={
                            "response_type": "ephemeral",
                            "text": (
                                f"Please use the assistant in <#{SLACK_ALLOWED_CHANNEL}>."
                            ),
                        },
                    )
            except Exception:
                pass
        return
    lang = await _user_lang(user)

    name = command.lstrip("/")
    if name in ("wiki-lang", "wiki-lingua"):
        if arg in ("auto",):
            set_pref(user, "")
            _lang_cache.pop(user, None)
            await _post(channel, _text(lang or "en", "langSet", code="AUTO"))
            return
        code = arg[:2]
        if code in SUPPORTED_LANGS:
            set_pref(user, code)
            _lang_cache.pop(user, None)
            await _post(channel, _text(code, "langSet", code=code.upper()))
        else:
            current = (get_pref(user) or lang or "auto").upper()
            await _post(channel, _text(lang, "langUsage", current=current))
        return

    if name in ("wiki-help", "wiki-aiuto"):
        # Comandi e nomi sono internazionali: help sempre in inglese.
        await _post(channel, _text("en", "help"))
        return

    if name in ("wiki-new", "wiki-nuova"):
        if payload.get("channel_name") == "directmessage":
            intro = (
                _text("en", "dmIntro", channel=SLACK_HOME_CHANNEL)
                if SLACK_HOME_CHANNEL
                else _text("en", "dmDisabled")
            )
            await _post(channel, intro + "\n\n" + _text("en", "dmHowTo"))
        else:
            await _post(channel, _text(lang, "newChatChannel"))
        return

    if name in ("wiki-news", "wiki-novita"):
        from wiki_assistant.slack_news import build_box, real_releases

        releases = real_releases(100)
        if not releases:
            await _post(channel, _text(lang, "noNews"))
            return
        text, blocks = build_box(lang, releases, str(releases[0].get("ts") or ""))
        await _post(channel, text, None, blocks)
        return


def verify_request(body: bytes, timestamp: str, signature: str) -> bool:
    """Verifica la firma delle richieste HTTP di Slack."""
    if not SLACK_SIGNING_SECRET or not timestamp or not signature:
        return False
    try:
        if abs(time.time() - int(timestamp)) > 300:
            return False
    except (TypeError, ValueError):
        return False
    base = b"v0:" + timestamp.encode() + b":" + body
    expected = "v0=" + hmac.new(
        SLACK_SIGNING_SECRET.encode(), base, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)


async def handle_payload(payload: dict) -> None:
    """Gestisce un event_callback (via Socket Mode o via HTTP)."""
    if payload.get("type") != "event_callback":
        return
    event_id = payload.get("event_id") or ""
    if event_id:
        if event_id in _seen:
            return
        _seen.add(event_id)
        if len(_seen) > 500:
            _seen.clear()
    await _safe_handle(payload.get("event") or {})


async def _slack_user_name(user_id: str) -> str:
    if not user_id:
        return ""
    data = await _get_api("users.info", user=user_id)
    user = data.get("user") or {}
    return (user.get("real_name") or user.get("name") or user_id)[:80]


async def _save_feedback(
    channel: str,
    message_ts: str,
    user: str,
    rating: str,
    comment: str = "",
) -> None:
    from wiki_assistant.feedback import add_feedback

    row = find_message(channel, message_ts)
    if not row:
        return
    if not register_vote(channel, message_ts, user):
        return
    lang = row.get("language") or ""
    reporter = await _slack_user_name(user)
    await asyncio.to_thread(
        add_feedback,
        rating=rating,
        session_id="",
        language=lang,
        question=row.get("question") or "",
        answer=row.get("answer") or "",
        comment=comment[:1000],
        reporter=reporter,
    )
    await _post(channel, _text(lang, "fbThanks"), message_ts)


async def _open_comment_modal(trigger_id: str, channel: str, message_ts: str, lang: str) -> None:
    """Popup per il commento del 👎 (come il campo del sito)."""
    await _api(
        "views.open",
        trigger_id=trigger_id,
        view={
            "type": "modal",
            "callback_id": "fb_comment",
            "private_metadata": json.dumps(
                {"channel": channel, "ts": message_ts, "lang": lang}
            ),
            "title": {"type": "plain_text", "text": "Feedback"},
            "submit": {"type": "plain_text", "text": _text(lang, "fbSend")},
            "close": {"type": "plain_text", "text": _text(lang, "fbCancel")},
            "blocks": [
                {
                    "type": "input",
                    "block_id": "comment",
                    "optional": True,
                    "label": {"type": "plain_text", "text": _text(lang, "fbLabel")},
                    "element": {
                        "type": "plain_text_input",
                        "action_id": "text",
                        "multiline": True,
                    },
                }
            ],
        },
    )


async def _open_lang_modal(trigger_id: str, channel: str, message_ts: str, user: str, lang: str, action_id: str) -> None:
    if action_id != "lang_open":
        return
    current = get_pref(user) or "auto"
    text_lang = get_pref(user) or (lang if lang in SUPPORTED_LANGS else "en")
    options = [
        {"text": {"type": "plain_text", "text": "Auto"}, "value": "auto"},
        *[
            {"text": {"type": "plain_text", "text": code.upper()}, "value": code}
            for code in SUPPORTED_LANGS
        ],
    ]
    initial = next((o for o in options if o["value"] == current), options[0])
    await _api(
        "views.open",
        trigger_id=trigger_id,
        view={
            "type": "modal",
            "callback_id": "lang_select",
            "private_metadata": json.dumps({"channel": channel, "ts": message_ts}),
            "title": {"type": "plain_text", "text": _text(text_lang, "langTitle")},
            "submit": {"type": "plain_text", "text": _text(text_lang, "fbSend")},
            "close": {"type": "plain_text", "text": _text(text_lang, "fbCancel")},
            "blocks": [
                {
                    "type": "input",
                    "block_id": "lang",
                    "label": {"type": "plain_text", "text": _text(text_lang, "langLabel")},
                    "element": {
                        "type": "static_select",
                        "action_id": "code",
                        "options": options,
                        "initial_option": initial,
                    },
                }
            ],
        },
    )


async def _handle_interaction(payload: dict) -> None:
    """Pulsanti 👍/👎 e popup del commento."""
    kind = payload.get("type")
    if SLACK_ALLOWED_CHANNEL:
        inter_channel = (payload.get("channel") or {}).get("id") or ""
        if inter_channel and inter_channel != SLACK_ALLOWED_CHANNEL:
            return
    print(
        f"[slack] interazione {kind}: "
        f"{[a.get('action_id') for a in (payload.get('actions') or [])]}",
        flush=True,
    )

    if kind == "block_actions":
        actions = payload.get("actions") or []
        if not actions:
            return
        action = actions[0]
        action_id = action.get("action_id")
        if action_id not in ("fb_up", "fb_down", "lang_open", "close_thread", "share_thread", "news_select"):
            return

        user = (payload.get("user") or {}).get("id") or ""
        channel = (payload.get("channel") or {}).get("id") or ""
        message_ts = (payload.get("message") or {}).get("ts") or ""

        if action_id == "news_select":
            from wiki_assistant.slack_news import build_box, real_releases

            selected = ((action.get("selected_option") or {}).get("value") or "")
            lang = get_pref(user) or "en"
            text, blocks = build_box(lang, real_releases(100), selected)
            await _update(channel, message_ts, text, blocks)
            return

        row = find_message(channel, message_ts)
        if not row:
            return
        lang = row.get("language") or ""

        if action_id == "fb_up":
            await _save_feedback(channel, message_ts, user, "up")
            return

        if action_id == "close_thread":
            # Cancella tutti i messaggi del bot nella conversazione (thread),
            # lasciando le domande degli utenti.
            thread = (payload.get("message") or {}).get("thread_ts") or message_ts
            replies = await _get_api(
                "conversations.replies", channel=channel, ts=thread, limit=200
            )
            for item in replies.get("messages") or []:
                if item.get("bot_id") or item.get("user") == _bot_user_id:
                    await _api("chat.delete", channel=channel, ts=item.get("ts"))
            return

        if action_id == "share_thread":
            link = (
                f"{_workspace_url}archives/{channel}/p"
                f"{message_ts.replace('.', '')}"
            )
            await _post(channel, f"📢 <{link}|Conversazione>", None)
            await _post(channel, _text(lang, "fbShared"), message_ts)
            return

        trigger = payload.get("trigger_id") or ""
        if not trigger:
            return
        if action_id == "fb_down":
            await _open_comment_modal(trigger, channel, message_ts, lang)
        else:
            await _open_lang_modal(trigger, channel, message_ts, user, lang, action_id)
        return

    if kind == "view_submission":
        view = payload.get("view") or {}
        if view.get("callback_id") == "lang_select":
            meta = {}
            try:
                meta = json.loads(view.get("private_metadata") or "{}")
            except Exception:
                meta = {}
            code = ""
            try:
                code = (
                    view.get("state", {})
                    .get("values", {})
                    .get("lang", {})
                    .get("code", {})
                    .get("selected_option", {})
                    .get("value")
                    or ""
                )
            except Exception:
                code = ""
            user = (payload.get("user") or {}).get("id") or ""
            if code == "auto":
                code = ""
            if code in SUPPORTED_LANGS or code == "":
                set_pref(user, code)
                _lang_cache.pop(user, None)
                if code:
                    await _post(
                        meta.get("channel") or "",
                        _text(code, "langSet", code=code.upper()),
                        meta.get("ts") or None,
                    )
                else:
                    await _post(
                        meta.get("channel") or "",
                        "🌍 Auto: rispondo nella lingua del messaggio (default English).",
                        meta.get("ts") or None,
                    )
            return
        if view.get("callback_id") != "fb_comment":
            return
        try:
            meta = json.loads(view.get("private_metadata") or "{}")
        except Exception:
            return
        comment = ""
        try:
            comment = (
                view.get("state", {})
                .get("values", {})
                .get("comment", {})
                .get("text", {})
                .get("value")
                or ""
            )
        except Exception:
            comment = ""
        user = (payload.get("user") or {}).get("id") or ""
        await _save_feedback(
            meta.get("channel") or "",
            meta.get("ts") or "",
            user,
            "down",
            comment.strip(),
        )


async def _safe_interaction(payload: dict) -> None:
    try:
        await _handle_interaction(payload)
    except Exception as exc:
        print(f"[slack] interazione: {exc}", flush=True)


async def _safe_slash(payload: dict) -> None:
    try:
        await _handle_slash(payload)
    except Exception as exc:
        print(f"[slack] comando: {exc}", flush=True)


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

            if kind == "interactive":
                payload = message.get("payload") or {}
                if payload.get("type") in ("block_actions", "view_submission"):
                    asyncio.create_task(_safe_interaction(payload))
                continue

            if kind == "slash_commands":
                asyncio.create_task(_safe_slash(message.get("payload") or {}))
                continue

            if kind != "events_api":
                continue

            payload = message.get("payload") or {}
            asyncio.create_task(handle_payload(payload))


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
    global _workspace_url
    _workspace_url = (info.get("url") or "https://slack.com/").rstrip("/") + "/"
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
