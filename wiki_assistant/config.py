import os

from dotenv import load_dotenv

load_dotenv()


def _env(name: str, default: str = "") -> str:
    """Read an env var, falling back to the default when empty or missing."""
    return os.getenv(name, "").strip() or default


# ---------------------------------------------------------------------------
# OpenCode (Console API) - provider principale per LLM e visione
# ---------------------------------------------------------------------------
OPENCODE_API_KEY: str = _env("OPENCODE_API_KEY")
OPENCODE_MODEL: str = _env("OPENCODE_MODEL", "deepseek-v4.1-flash")

# Piano Go: https://opencode.ai/inference/go/openai/v1
# Piano pay-as-you-go: https://opencode.ai/inference/openai/v1
OPENCODE_BASE_URL: str = _env(
    "OPENCODE_BASE_URL", "https://opencode.ai/inference/go/openai/v1"
)

# Header obbligatorio sul piano Go: serve a instradare la conversazione e a
# riusare la prompt cache. Deve essere stabile tra le richieste.
OPENCODE_SESSION_ID: str = _env("OPENCODE_SESSION_ID", "ses_wiki_assistant_golfsuite")

# Il piano Go si aspetta traffico "coding agent": serve un user agent proprio
# invece di quello generico della libreria HTTP.
OPENCODE_USER_AGENT: str = _env("OPENCODE_USER_AGENT", "wiki-assistant/1.0")

# Modello per la descrizione delle immagini del wiki (vision).
# Di default lo stesso modello della chat.
VISION_MODEL: str = _env("VISION_MODEL", "deepseek-v4.1-flash")

# Sforzo di ragionamento del modello in chat: none | minimal | low | medium | high.
# Vuoto = default del modello. "none" risponde prima ma ragiona meno.
CHAT_REASONING_EFFORT: str = _env("CHAT_REASONING_EFFORT", "")

# ---------------------------------------------------------------------------
# Embeddings
# ---------------------------------------------------------------------------
# fastembed = modello locale, nessuna API esterna (default)
# openrouter = embedding remoto (solo fallback)
EMBEDDING_PROVIDER: str = _env("EMBEDDING_PROVIDER", "fastembed")
EMBEDDING_MODEL: str = _env(
    "EMBEDDING_MODEL",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
)
EMBEDDING_DIMENSIONS: int = int(_env("EMBEDDING_DIMENSIONS", "384"))

# ---------------------------------------------------------------------------
# OpenRouter (opzionale: usato solo come fallback per le embeddings)
# ---------------------------------------------------------------------------
OPENROUTER_API_KEY: str = _env("OPENROUTER_API_KEY")
OPENROUTER_MODEL: str = _env("OPENROUTER_MODEL", "openai/gpt-4o")
OPENROUTER_BASE_URL: str = _env("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")

# ---------------------------------------------------------------------------
# Wiki / Confluence
# ---------------------------------------------------------------------------
WIKI_BASE_URL: str = _env("WIKI_BASE_URL")
WIKI_SPACES: list[str] = [
    s.strip() for s in _env("WIKI_SPACES", "GOLIT").split(",") if s.strip()
]
WIKI_EMAIL: str = _env("WIKI_EMAIL")
WIKI_API_TOKEN: str = _env("WIKI_API_TOKEN")

# ---------------------------------------------------------------------------
# Database (PostgreSQL with pgvector)
# ---------------------------------------------------------------------------
DATABASE_URL: str = _env(
    "DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
)

# URL pubblico del servizio: serve a costruire link assoluti (immagini del wiki).
PUBLIC_BASE_URL: str = _env("PUBLIC_BASE_URL", "https://wiki-assistant.henrydev.it")

# URL della chat: vuoto = chat web interna (/chat). Impostalo al canale Slack
# se vuoi che "Vai alla chat" apra Slack (es. https://...slack.com/archives/C...).
CHAT_URL: str = _env("CHAT_URL", "")
# Link d'invito al workspace Slack (mostrato solo nell'admin, dietro login).
SLACK_INVITE_URL: str = _env("SLACK_INVITE_URL", "")

# ---------------------------------------------------------------------------
# Aggiornamento automatico
# ---------------------------------------------------------------------------
# Quante ore indietro guardare. Ampia di proposito: cosi' il fuso orario di
# Confluence non puo' farci perdere una modifica.
POLL_LOOKBACK_HOURS: int = int(_env("POLL_LOOKBACK_HOURS", "6"))
# Controllo randomico: ogni quanto il poller si sveglia (secondi).
POLL_INTERVAL_SECONDS: int = int(_env("POLL_INTERVAL_SECONDS", "120"))
# Finestra randomica tra un controllo e il successivo (minuti).
POLL_MIN_MINUTES: int = int(_env("POLL_MIN_MINUTES", "8"))
POLL_MAX_MINUTES: int = int(_env("POLL_MAX_MINUTES", "30"))

# ---------------------------------------------------------------------------
# Webhook per l'aggiornamento automatico (Confluence)
# ---------------------------------------------------------------------------
# Token condiviso: va messo nell'URL del webhook configurato in Confluence.
WEBHOOK_SECRET: str = _env("WEBHOOK_SECRET")

# ---------------------------------------------------------------------------
# Slack (Socket Mode): stesso assistente dentro Slack
# ---------------------------------------------------------------------------
# Bot token (xoxb-...) per inviare messaggi; app token (xapp-...) per la Socket Mode.
# Se mancano, l'integrazione Slack resta spenta.
SLACK_BOT_TOKEN: str = _env("SLACK_BOT_TOKEN")
SLACK_APP_TOKEN: str = _env("SLACK_APP_TOKEN")
# Firma delle richieste HTTP di Slack (Events API).
SLACK_SIGNING_SECRET: str = _env("SLACK_SIGNING_SECRET")

# Canale Slack in cui l'assistente risponde (ID canale, es. C0123456789).
# Se impostato, l'assistente ignora tutti gli altri canali e i DM (niente chat privata).
SLACK_ALLOWED_CHANNEL: str = _env("SLACK_ALLOWED_CHANNEL", "")
# L'assistente risponde nei DM? Default: no (solo nei canali).
SLACK_DM_ENABLED: bool = _env("SLACK_DM_ENABLED", "false").lower() in (
    "1", "true", "yes", "on",
)
# Canale suggerito quando qualcuno scrive in DM (per il messaggio di rimando).
SLACK_HOME_CHANNEL: str = _env("SLACK_HOME_CHANNEL", "")
# Canale dove pubblicare automaticamente le note di rilascio (vuoto = SLACK_HOME_CHANNEL)
SLACK_NEWS_CHANNEL: str = _env("SLACK_NEWS_CHANNEL", "")

# ---------------------------------------------------------------------------
# Pannello admin (feedback / note di rilascio)
# ---------------------------------------------------------------------------
# Utenti separati da virgola nel formato utente:password
# Esempio: ADMIN_USERS=henry:abc123,roman:def456
# Se vuoto, /admin e' disattivato.
ADMIN_USERS: str = _env("ADMIN_USERS", "")

# Segreto per firmare il cookie di sessione del pannello admin.
# Se vuoto usa WEBHOOK_SECRET (va bene, ma meglio uno dedicato).
ADMIN_SESSION_SECRET: str = _env("ADMIN_SESSION_SECRET", "")

# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
APP_ENV: str = _env("APP_ENV", "development")
HOST: str = _env("HOST", "0.0.0.0")
PORT: int = int(_env("PORT", "7777"))
