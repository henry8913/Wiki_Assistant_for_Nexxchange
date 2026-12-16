<h1 align="center">Wiki Assistant — Nexxchange GolfSuite</h1>

Wiki Assistant è un assistente AI che risponde a qualsiasi domanda sul manuale **GolfSuite** di Nexxchange. Scrivi una domanda in linguaggio naturale, lui cerca nelle pagine Confluence e restituisce la risposta più pertinente spiegata con parole sue, citando sempre la fonte esatta con link. Parla italiano, inglese e altre lingue, ricorda le conversazioni precedenti e conosce anche il sito aziendale Nexxchange per contesto extra. Funziona dal browser — niente installazione, niente plugin.

<p align="center">
  <img src="IMG/1a.png" alt="Wiki Assistant" width="100%">
</p>

<p align="center">
  <a href="https://wiki-assistant.henrydev.it/chat" style="display:inline-block;padding:12px 28px;background:#79CAF7;color:#fff;border-radius:40px;text-decoration:none;font-weight:600;font-size:18px">🌐 Provalo ora</a>
</p>

---

## Indice

- [🏗️ Architettura](#architettura)
- [🛠️ Stack tecnologico](#stack-tecnologico)
- [📁 Struttura del progetto](#struttura-del-progetto)
- [🤖 Come funziona](#come-funziona)
- [🔑 Variabili d'ambiente](#variabili-dambiente)
- [🐳 Setup con Docker](#setup-con-docker)
- [💻 Sviluppo locale](#sviluppo-locale)
- [🌐 Accesso](#accesso)
- [🚀 Deploy automatico](#deploy-automatico)
- [⚙️ Comandi Docker](#comandi-docker)

---

## 🏗️ Architettura

Wiki Assistant implementa una pipeline **RAG (Retrieval-Augmented Generation)**:

```
Confluence Wiki ─┐
PDF locali      ├──>  Chunking  ──>  Embedding  ──>  pgvector (PostgreSQL)
Sito Nexxchange ─┘                                        │
                       ┌──────────────────────────────────┘
                       │
User  ──>  Chat UI  ──>  FastAPI  ──>  Agno Agent  ──>  Retrieval  ──>  LLM (OpenCode)  ──>  Risposta + Fonti
```

1. **Indicizzazione**: un unico comando raccoglie le pagine Confluence, i PDF in `wiki_update/` e il sito Nexxchange, li suddivide in chunk e li vettorizza in PostgreSQL con pgvector.
2. **Ricerca**: quando un utente fa una domanda, il sistema cerca i chunk più simili semanticamente nel database.
3. **Generazione**: l'Agno Agent passa i chunk recuperati come contesto al LLM, che genera una risposta citando le fonti.

Ogni fonte è tracciata con la sua versione/fingerprint: alla riesecuzione vengono aggiornati **solo** i documenti cambiati, senza duplicati né re-embedding inutile.

---

## 🛠️ Stack tecnologico

| Componente | Tecnologia | Ruolo |
|---|---|---|
| Framework AI | [Agno](https://github.com/agno-agi/agno) | Orchestra agente, knowledge base e sessioni |
| LLM | [OpenCode Console](https://opencode.ai/docs/zen/) (`deepseek-v4.1-flash`) | Generazione risposte |
| Embedding | [FastEmbed](https://qdrant.github.io/fastembed/) locale, multilingue | Vettorizzazione chunk (384 dim, senza API esterna) |
| Database | PostgreSQL 16 + [pgvector](https://github.com/pgvector/pgvector) | Ricerca semantica vettoriale |
| Backend | [FastAPI](https://fastapi.tiangolo.com/) | API REST e serving pagine |
| Frontend | HTML / CSS / JS vanilla | Chat widget e pagina intera |
| PDF | [pypdf](https://pypi.org/project/pypdf/) | Estrazione testo dai PDF locali |
| Container | [Docker](https://www.docker.com/) + Docker Compose | Ambiente isolato |
| Deploy | [GitHub Actions](https://github.com/features/actions) | Auto-deploy su push |
| Server | Oracle Linux, Nginx Proxy Manager | Hosting produzione |

---

## 📁 Struttura del progetto

```
wiki_assistant/
├── agent.py                  # Configurazione Agno Agent (prompt, modello)
├── main.py                   # Entrypoint FastAPI, routing, static files
├── config.py                 # Variabili d'ambiente e costanti
├── knowledge.py              # Knowledge base Agno + pgvector
├── db.py                     # Connessioni PostgreSQL (sessioni + knowledge)
├── utils.py                  # Utility (formattazione fonti, troncamento)
├── ingest/
│   ├── confluence.py         # Crawler pagine Confluence
│   ├── image_descriptor.py   # Descrizione immagini via vision LLM
│   ├── image_handler.py      # Download e gestione immagini
│   ├── local_docs.py         # Ingestion PDF locali da wiki_update/
│   ├── run_ingest.py         # Script principale: Confluence + PDF + sito
│   └── run_ingest_website.py # Crawler sito Nexxchange
├── static/
│   ├── chat.html             # Pagina chat full-screen
│   ├── widget.js             # Widget chat fluttuante
│   └── widget.css            # Stili chat (widget + full-page)

.github/workflows/
└── deploy.yml                # GitHub Actions deploy

docker-compose.yml            # Servizi bot + db
Dockerfile                    # Multi-stage: base, bot, ingest
entrypoint.sh                 # Entrypoint container bot
.env.example                  # Template variabili d'ambiente
```

---

## 🤖 Come funziona

### Agente (agent.py)

L'agente è configurato con:
- Modello LLM su OpenCode Go (configurabile via `OPENCODE_MODEL`)
- Knowledge base collegata al vettoriale
- **Memoria della conversazione**: gli ultimi 10 scambi restano nel contesto
  (l'utente può dire "e per il torneo?", "quello di prima", senza ripetere tutto)
- Prompt di sistema in italiano: istruzioni su come rispondere, citare le fonti, dare esempi, nessun LaTeX

### Knowledge base (knowledge.py)

La knowledge base usa:
- **PgVector** come vettoriale
- **Retriever custom** (`retriever.py`): unisce la ricerca ibrida di Agno con un boost lessicale sui termini *rari* della domanda (es. "Platzhalter"), che la sola ricerca vettoriale tende a perdere
- **FastEmbed locale** (`paraphrase-multilingual-MiniLM-L12-v2`, 384 dimensioni): multilingue e senza alcuna API esterna, il modello è già dentro l'immagine Docker
- Tabella `knowledge_contents` per i metadati dei documenti

Se cambi il modello di embedding la dimensione dei vettori cambia: la tabella `wiki_knowledge_vectors` viene ricreata automaticamente e il contenuto va re-indicizzato.

### Ingestion (run_ingest.py)

Un solo comando ingestion raccoglie **tutte** le fonti:

1. **Confluence** — si connette via API (Basic Auth), scansiona gli spazi configurati (`WIKI_SPACES`), estrae il testo di ogni pagina e ne genera le descrizioni delle immagini (via vision LLM). Gli spazi inesistenti/non accessibili vengono saltati con un warning.
2. **PDF locali** — legge tutti i `*.pdf` presenti in `wiki_update/` (vedi sotto), un file per ogni documentazione che ti viene passata.
3. **Sito Nexxchange** — crawler BFS su `https://www.nexxchange.com` (max 30 pagine), saltabile con `--no-website`.

Ogni fonte salva la propria **versione/fingerprint** nei metadati, quindi una nuova esecuzione:

- salta i documenti invariati (`up to date`)
- cancella i vecchi chunk e reinserisce quelli cambiati
- aggiunge i nuovi file

Le **immagini** delle pagine vengono scaricate e descritte (max 3 per pagina, le più
grandi) e allegate al chunk come `images: [{url, description}]`: così l'assistente può
mostrarle dentro la risposta senza creare chunk extra che confonderebbero la ricerca.
Sono servite pubblicamente su `/wiki-images/...` (nessun login Confluence richiesto).
Per saltarle: `--no-images`.

### 📄 Documentazione PDF locale (`wiki_update/`)

Metti qui qualsiasi PDF che vuoi rendere disponibile all'assistente:

```
wiki_update/
├── Guida_addebiti_soci_v23.pdf
├── Migrazione_club_Nexxchange.pdf
├── Modelli_di_fattura_Nexxchange.pdf
└── Stagioni_Nexxchange.pdf
```

La cartella è montata nel container (`./wiki_update:/app/wiki_update:ro`), quindi puoi **aggiungere o sostituire PDF senza ricostruire l'immagine**: basta rilanciare l'ingestion. Un file con lo stesso nome e contenuto diverso viene riconosciuto come aggiornato e sostituito automaticamente.

---

## 🔑 Variabili d'ambiente

| Variabile | Obbligatoria | Descrizione |
|---|---|---|
| `OPENCODE_API_KEY` | ✅ | Chiave API da [opencode.ai/console](https://opencode.ai/console) → *Account › Personal API keys* |
| `OPENCODE_MODEL` | ✅ | Modello LLM (default `deepseek-v4.1-flash`) |
| `OPENCODE_BASE_URL` | ❌ | Base URL OpenAI-compatible (Go: `https://opencode.ai/inference/go/openai/v1`) |
| `OPENCODE_SESSION_ID` | ❌ | Header `x-opencode-session` richiesto dal piano Go |
| `OPENCODE_USER_AGENT` | ❌ | User-Agent "coding agent" richiesto dal piano Go |
| `CHAT_REASONING_EFFORT` | ❌ | Ragionamento del modello in chat (`none` = più veloce) |
| `PUBLIC_BASE_URL` | ❌ | URL pubblico, usato per i link assoluti alle immagini |
| `WEBHOOK_SECRET` | ❌ | Token del webhook Confluence (aggiornamento automatico) |
| `VISION_MODEL` | ❌ | Modello per la descrizione delle immagini (default `deepseek-v4.1-flash`) |
| `EMBEDDING_PROVIDER` | ❌ | `fastembed` (default, locale) oppure `openrouter` |
| `EMBEDDING_MODEL` | ❌ | Modello di embedding locale multilingue |
| `EMBEDDING_DIMENSIONS` | ❌ | Dimensione dei vettori (default `384`) |
| `WIKI_BASE_URL` | ✅ | URL base Confluence (es. `https://nexxchange.atlassian.net/wiki`) |
| `WIKI_SPACES` | ✅ | Chiavi spazi separati da virgola (es. `GOLIT,GOLFR`) |
| `WIKI_EMAIL` | ✅ | Email account Atlassian |
| `WIKI_API_TOKEN` | ✅ | API token da [id.atlassian.com/manage/api-tokens](https://id.atlassian.com/manage/api-tokens) |
| `DATABASE_URL` | ✅ | URI PostgreSQL (es. `postgresql+psycopg://ai:ai@db:5432/ai`) |
| `APP_ENV` | ❌ | `production` o `development` |
| `HOST` | ❌ | Host di ascolto (default `0.0.0.0`) |
| `PORT` | ❌ | Porta di ascolto (default `7777`) |

---

## 🐳 Setup con Docker

**Prerequisiti:** Docker e Docker Compose installati.

### 1. Prepara le chiavi

| Cosa ti serve | Dove prenderlo |
|---|---|
| OpenCode API key | [opencode.ai/console](https://opencode.ai/console) → *Account › Personal API keys* |
| API token Atlassian | [id.atlassian.com/manage/api-tokens](https://id.atlassian.com/manage/api-tokens) |

### 2. Configura

```bash
cp .env.example .env
# Apri .env e inserisci le tue chiavi
```

### 3. Avvia

```bash
docker compose up -d
```

### 4. Ingerisci tutto (Confluence + PDF locali + sito)

```bash
docker compose run --rm bot python -m wiki_assistant.ingest.run_ingest
```

Un solo comando addestra l'assistente su tutte le fonti.

Ci sono **tre livelli**, a seconda di cosa ti serve:

| Comando | Cosa fa | Quando usarlo |
|---|---|---|
| `run_ingest` | aggiorna i documenti nuovi/cambiati e **rimuove** quelli che non esistono più | uso quotidiano |
| `run_ingest --force` | ri-embedda **tutti** i documenti esistenti | se sospetti che qualcosa non sia stato preso |
| `run_ingest --reset` | **svuota** la knowledge base e ricostruisce **da zero** | ripartenza totale |

La pulizia automatica è la parte importante: a ogni run l'ingestion confronta il wiki
con quello che ha in memoria e **cancella i chunk orfani** — pagine eliminate da
Confluence, PDF tolti da `wiki_update/`, URL del sito che non esistono più. Così
l'assistente non risponde mai con informazioni che non ci sono più.

Per sicurezza la pulizia:
- non tocca le conversazioni salvate degli utenti
- salta gli spazi che in quel momento non sono raggiungibili (404, timeout)
- non viene eseguita sulle run parziali (`--spaces`)

`--reset` resta il "bottone nucleare" per quando vuoi ripartire davvero da zero:

```bash
docker compose run --rm bot python -m wiki_assistant.ingest.run_ingest --reset
```

L'applicazione sarà disponibile su `http://localhost:7777/chat`.

---

## 💻 Sviluppo locale

**Prerequisiti:** Python 3.12+, PostgreSQL con pgvector.

### 1. Clona e configura

```bash
git clone https://github.com/henry8913/Wiki_Assistant_for_Nexxchange.git
cd Wiki_Assistant_for_Nexxchange
cp .env.example .env
# Modifica DATABASE_URL per il tuo PostgreSQL locale:
# DATABASE_URL=postgresql+psycopg://user:pass@localhost:5432/nome_db
```

### 2. Installa dipendenze

```bash
pip install -r requirements.txt
```

### 3. Avvia

```bash
python -m wiki_assistant.main
```

### 4. Ingerisci dati

```bash
python -m wiki_assistant.ingest.run_ingest
```

---

## 🌐 Accesso

### Chat a pagina intera — [wiki-assistant.henrydev.it/chat](https://wiki-assistant.henrydev.it/chat)

> Se `CHAT_URL` è impostato nell'`.env` (es. il canale Slack), `/chat` reindirizza lì.
> La chat web resta disponibile su `/web` (o `/chat?web=1`), per test, widget e integrazioni future.

La versione principale: una pagina web con sfondo brand Nexxchange, ideale per l'uso quotidiano.

### Widget fluttuante

Aggiungi il pulsante chat su qualsiasi sito web. Incolla queste due righe nel HTML della pagina:

```html
<div id="ws-chat-widget"></div>
<script src="https://wiki-assistant.henrydev.it/static/widget.js"></script>
```

Il widget appare in basso a destra e si apre senza coprire il contenuto della pagina.

---

## 🌍 Multilingua

L'assistente risponde in **italiano, inglese, francese, tedesco e olandese** (le lingue
del wiki).

- La lingua di default è quella del **browser** (`navigator.language`): un utente in
  Francia apre la chat e riceve risposte in francese.
- In alto c'è un **selettore lingua** (IT / EN / FR / DE / NL): la scelta viene
  memorizzata nel browser e prevale su quella del browser.
- Il widget invia la lingua con l'header `x-user-language`; il backend la passa
  all'agente tramite le `dependencies`, che finiscono nel contesto del modello.
- Se l'utente scrive chiaramente in un'altra lingua, l'assistente segue l'utente.

---

## 🖼️ Immagini nelle risposte

Le guide del wiki sono piene di screenshot. Durante l'ingestion ogni pagina salva fino a
**3 immagini** (le più grandi) con una descrizione generata da un modello vision:

```json
"images": [{"url": "/wiki-images/GOLIT/554238045/att1657765907.png",
            "description": "Schermata del Database nominativi con la lista dei soci"}]
```

L'agente vede questo campo nel contesto e, quando è pertinente, inserisce l'immagine
nella risposta con `![descrizione](url)`. Le immagini sono servite da
`/wiki-images/...`, quindi si vedono anche senza essere loggati su Confluence.

---

## 🔐 Pannello admin

`/admin` è un back-office completo: feedback degli utenti, statistiche, filtri,
ricerca, export CSV e link diretto alla pagina wiki da correggere. Ha una **pagina
di login** dedicata, con sessione e pulsante **Esci** (utenti separati nel `.env`):

```env
ADMIN_USERS=henry:password1,roman:password2
```

- URL: `https://wiki-assistant.henrydev.it/admin` (redirect automatico al login)
- Sessione valida 8 ore (cookie firmato con `ADMIN_SESSION_SECRET`)
- Login protetto da blocco temporaneo dopo troppi tentativi
- Il feedback può includere **nome e club (facoltativi)**: l'admin sa da chi arriva
- **Esci** disconnette davvero (nessuna credenziale Basic memorizzata dal browser)
- Se `ADMIN_USERS` è vuoto, il pannello è disattivato
- Le credenziali stanno solo nel `.env`, mai nel repository

---

## 💬 Slack (Socket Mode)

Lo stesso assistente è disponibile **dentro Slack**: menzioni nei canali e
messaggi diretti. Usa la **Socket Mode**, quindi non serve esporre endpoint
pubblici né configurare il signing secret: il server apre una connessione in
uscita verso Slack.

```env
SLACK_BOT_TOKEN=xoxb-...   # invio messaggi
SLACK_APP_TOKEN=xapp-...   # connessione Socket Mode
```

- Se le due variabili sono vuote, l'integrazione resta **spenta**
- Un **thread = una conversazione**: la memoria funziona come nella chat web
- Le risposte includono link e **immagini** del wiki (max 3)
- Per usarlo in un canale: `/invite @Wiki Assistant`, poi menzionalo
- Per i DM: App Home → Messages Tab attiva

---

## 🚀 Deploy automatico

A ogni push sul branch `main`, GitHub Actions esegue il deploy sul server di produzione:

```yaml
# .github/workflows/deploy.yml
- Connessione SSH al server di produzione
- git pull origin main
- docker compose up --build -d
```

Il server è un Oracle Linux con Nginx Proxy Manager che fa da reverse proxy per `wiki-assistant.henrydev.it`.
L'host e l'utente SSH sono configurabili tramite i secret `SSH_HOST` e `SSH_USER` (in alternativa ai valori nel workflow).

---

## 🔄 Aggiornamento automatico della knowledge base

L'assistente non deve mai rispondere con informazioni vecchie. Ci sono **tre livelli**
di aggiornamento, così non serve lanciare niente a mano.

### 1. Webhook da Confluence (quasi in tempo reale)

Quando una pagina viene creata, modificata o cancellata, Confluence chiama:

```
POST https://wiki-assistant.henrydev.it/hooks/confluence?token=<WEBHOOK_SECRET>
```

Il bot risponde subito `202` e mette l'aggiornamento in coda. Dopo **90 secondi**
dall'ultimo evento (per raggruppare le modifiche ravvicinate) lancia la formazione una
volta sola. Non partono dieci formazioni se un collega modifica dieci pagine di fila.

Configurazione in Confluence: **Impostazioni spazio → Integrazioni → Webhook**, evento
`page_*`, URL come sopra. Il token è la variabile `WEBHOOK_SECRET` nel `.env`.

Stato del worker: `GET https://wiki-assistant.henrydev.it/hooks/status`

### 2. Poller sul server (nessuna configurazione)

Il bot stesso chiede a Confluence se ci sono pagine modificate (usando le credenziali
già nel `.env`, una sola chiamata API). Il controllo è **randomico**: il successivo
è programmato tra **8 e 30 minuti**, così non è un pattern fisso. Se non trova nulla
non registra nessuna release (niente righe vuote nelle note di rilascio).

Quindi anche **senza webhook** l'assistente si aggiorna da solo entro ~30 minuti,
senza cron esterni e senza toccare Confluence.

### 3. Cron ogni 6 ore (rete di sicurezza)

Se il webhook non parte (o non è configurato), il workflow `ingest.yml` rifà comunque
la formazione ogni 6 ore. Puoi anche lanciarlo a mano dal tab **Actions → Nightly Wiki
Ingestion → Run workflow**.

> Nota: GitHub disattiva i workflow schedulati dopo 60 giorni di inattività del
> repository. In quel caso basta un push (o riattivarli dal tab Actions).

### 4. Deploy dei PDF

Quando un commit contiene file in `wiki_update/`, il workflow di deploy lancia la
formazione subito dopo aver riavviato il bot. Quindi basta committare il PDF.

### Note di rilascio (cosa è cambiato)

Ogni formazione registra **cosa** è cambiato: pagine aggiunte, aggiornate e rimosse,
PDF e sito. La UI le mostra:

- **Badge sul campanello** in alto: quante formazioni con modifiche non hai ancora visto.
- **Pannello "Note di rilascio"**: elenco per data con le pagine toccate, lo spazio
  (GOLIT, GOLFR, GSN2, …) e il link diretto alla pagina Confluence.
- **Avviso**: quando una formazione finisce mentre hai la chat aperta, compare
  "📚 titolo pagina +N" e cliccandolo si apre l'elenco.

### L'assistente resta online

La formazione gira in un **processo separato**: il bot continua a rispondere e le
nuove informazioni sono **già attive alla domanda successiva** — nessun riavvio e
nessun refresh della pagina.

- Le conversazioni non si perdono mai (sono nel database e nel browser).
- Un **lock condiviso** impedisce che due formazioni partano insieme (poller,
  webhook e comando manuale si mettono in fila).
- Quando una formazione finisce, chi ha la chat aperta vede un avviso discreto
  *"📚 Wiki aggiornato: le nuove informazioni sono già attive"*.
- L'unico stop reale è ~10-20 secondi durante un **deploy di codice**; il widget
  riprova da solo.

### Riepilogo

| Cosa cambia | Come viene rilevato | Quando |
|---|---|---|
| Pagina Confluence modificata/creata | webhook (se configurato) | ~2 minuti |
| Pagina Confluence modificata/creata | poller nel bot | ~5-30 minuti |
| Pagina cancellata | cron / formazione completa | entro 6 ore |
| PDF aggiunto in `wiki_update/` | commit → deploy | al push |
| Tutto | comando manuale | quando vuoi |

---

## ⚙️ Comandi Docker

```bash
# Log in tempo reale
docker compose logs -f bot

# Ricostruisci i container dopo modifiche al codice
docker compose up --build -d

# Ingestion completa: Confluence + PDF in wiki_update/ + sito Nexxchange
# (aggiorna solo ciò che è cambiato)
docker compose run --rm bot python -m wiki_assistant.ingest.run_ingest

# Ingestion forzata: re-indicizza tutto (i documenti rimossi dal wiki restano)
docker compose run --rm bot python -m wiki_assistant.ingest.run_ingest --force

# Ingestion da zero: svuota la knowledge base e la ricostruisce
docker compose run --rm bot python -m wiki_assistant.ingest.run_ingest --reset

# Solo Confluence + PDF, senza il sito aziendale
docker compose run --rm bot python -m wiki_assistant.ingest.run_ingest --no-website

# Salta le immagini del wiki (più veloce, risposte solo testo)
docker compose run --rm bot python -m wiki_assistant.ingest.run_ingest --no-images

# Ingerisci solo spazi specifici del wiki (salta sito)
docker compose run --rm bot python -m wiki_assistant.ingest.run_ingest --spaces "GOLIT"

# Ingerisci solo i PDF locali
docker compose run --rm bot python -c "from wiki_assistant.ingest.local_docs import ingest_local_pdfs; ingest_local_pdfs()"

# Terminale interattivo nel container bot
docker compose run --rm bot bash

# Ferma tutto
docker compose down

# Ferma e cancella il database (perde i dati)
docker compose down -v
```
---

<p align="center">
  <img src="IMG/3a.jpeg" alt="banner" width="100%">
</p>

<div style="display:flex;justify-content:space-between;align-items:center">
  <div>
    <a href="https://nexxchange.atlassian.net/wiki">Confluence Wiki</a> ·
    <a href="https://www.nexxchange.com">Nexxchange.com</a><br>
    <small>Wiki Assistant per Nexxchange GolfSuite</small>
  </div>
  <img src="IMG/2a.png" alt="footer" width="25%">
</div>
