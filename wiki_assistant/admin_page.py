"""Pagina del pannello admin (HTML server-side)."""

import re
from html import escape

GITHUB_URL = "https://github.com/henry8913/Wiki_Assistant_for_Nexxchange"

LANG_INFO = {
    "it": ("🇮🇹", "IT"),
    "en": ("🇬🇧", "EN"),
    "fr": ("🇫🇷", "FR"),
    "de": ("🇩🇪", "DE"),
    "nl": ("🇳🇱", "NL"),
}

I18N = {
    "it": {
        "subtitle": "Nexxchange · pannello interno",
        "logout": "Esci",
        "back": "← Torna alla chat",
        "lead": "Feedback lasciati dagli utenti. Servono a capire quale pagina della wiki va migliorata: l'assistente non cambia da solo.",
        "useful": "Risposte utili",
        "total": "Feedback negativi",
        "toReview": "Da rivedere",
        "resolved": "Risolti",
        "fOpen": "Da rivedere",
        "fResolved": "Risolti",
        "fAll": "Tutti",
        "lAll": "Tutte le lingue",
        "search": "Cerca…",
        "csv": "Scarica CSV",
        "context": "Vedi contesto della risposta",
        "openWiki": "Apri la pagina wiki",
        "resolve": "Segna risolto",
        "reopen": "Riapri",
        "by": "da",
        "empty": "Nessun feedback con questi filtri. 🎉",
        "footer": "Le modifiche alla wiki vengono riprese dall'assistente entro ~30 minuti.",
        "releases": "Note di rilascio",
        "sessions": "Conversazioni",
        "noReleases": "Nessuna release recente.",
        "noSessions": "Nessuna conversazione recente.",
        "exchanges": "scambi",
        "langFixed": "Lingua sistemata",
        "close": "Chiudi",
    },
    "en": {
        "subtitle": "Nexxchange · internal panel",
        "logout": "Log out",
        "back": "← Back to chat",
        "lead": "Feedback left by users. It shows which wiki page needs improvement: the assistant does not change by itself.",
        "useful": "Useful answers",
        "total": "Negative feedback",
        "toReview": "To review",
        "resolved": "Resolved",
        "fOpen": "To review",
        "fResolved": "Resolved",
        "fAll": "All",
        "lAll": "All languages",
        "search": "Search…",
        "csv": "Download CSV",
        "context": "Show answer context",
        "openWiki": "Open wiki page",
        "resolve": "Mark as resolved",
        "reopen": "Reopen",
        "by": "by",
        "empty": "No feedback with these filters. 🎉",
        "footer": "Wiki changes are picked up by the assistant within ~30 minutes.",
        "releases": "Release notes",
        "sessions": "Conversations",
        "noReleases": "No recent releases.",
        "noSessions": "No recent conversations.",
        "exchanges": "exchanges",
        "langFixed": "Language fixed",
        "close": "Close",
    },
    "de": {
        "subtitle": "Nexxchange · internes Panel",
        "logout": "Abmelden",
        "back": "← Zurück zum Chat",
        "lead": "Nutzer-Feedback. Zeigt, welche Wiki-Seite verbessert werden muss: der Assistent ändert sich nicht von selbst.",
        "useful": "Hilfreiche Antworten",
        "total": "Negatives Feedback",
        "toReview": "Zu prüfen",
        "resolved": "Erledigt",
        "fOpen": "Zu prüfen",
        "fResolved": "Erledigt",
        "fAll": "Alle",
        "lAll": "Alle Sprachen",
        "search": "Suchen…",
        "csv": "CSV herunterladen",
        "context": "Antwortkontext anzeigen",
        "openWiki": "Wiki-Seite öffnen",
        "resolve": "Als erledigt markieren",
        "reopen": "Wieder öffnen",
        "by": "von",
        "empty": "Kein Feedback mit diesen Filtern. 🎉",
        "footer": "Wiki-Änderungen werden vom Assistenten innerhalb von ~30 Minuten übernommen.",
        "releases": "Versionshinweise",
        "sessions": "Gespräche",
        "noReleases": "Keine neuen Releases.",
        "noSessions": "Keine neuen Gespräche.",
        "exchanges": "Austausch",
        "langFixed": "Sprache korrigiert",
        "close": "Schließen",
    },
}


def extract_wiki_link(answer: str) -> str:
    """Primo link a una pagina Confluence citato nella risposta."""
    match = re.search(r"https?://[^\s)\]]*atlassian\.net/wiki/[^\s)\]]+", answer or "")
    if match:
        return match.group(0)
    match = re.search(r"https?://[^\s)\]]+", answer or "")
    return match.group(0) if match else ""


def _lang(code: str) -> tuple[str, str]:
    return LANG_INFO.get((code or "")[:2], ("", (code or "?").upper()[:2]))


def render(
    *,
    user: str,
    ui: str,
    status: str,
    lang: str,
    q: str,
    data: dict,
    releases: list[dict],
    sessions: list[dict],
) -> str:
    t = I18N.get(ui if ui in I18N else "it", I18N["it"])
    totals = data.get("totals", {})
    up = totals.get("up", 0)
    down = totals.get("down", 0)
    open_count = data.get("open", 0)
    resolved_count = data.get("resolved", 0)

    items_html = []
    for item in data.get("latest_negative", []):
        when = item.get("when") or ""
        flag, code = _lang(item.get("language"))
        question = escape(item.get("question") or "")
        answer = escape(item.get("answer") or "")
        comment = escape(item.get("comment") or "")
        is_open = (item.get("status") or "open") != "resolved"
        resolved_lang = (item.get("resolved_lang") or "").upper()
        resolved_by = escape(item.get("resolved_by") or "")
        wiki_link = extract_wiki_link(item.get("answer") or "")

        status_html = (
            f'<span class="st open">{t["toReview"]}</span>'
            if is_open
            else f'<span class="st done">{t["resolved"]}{" · " + resolved_lang if resolved_lang else ""}'
                 f'{(" " + t["by"] + " " + resolved_by) if resolved_by else ""}</span>'
        )
        comment_html = f'<div class="comment">💬 {comment}</div>' if comment else ""
        wiki_html = (
            f'<a class="btn" href="{escape(wiki_link)}" target="_blank" rel="noopener">{t["openWiki"]}</a>'
            if wiki_link
            else ""
        )

        options = "".join(
            f'<option value="{k}"{" selected" if k == (item.get("language") or "")[:2] else ""}>{v[1]}</option>'
            for k, v in LANG_INFO.items()
        )
        if is_open:
            action = (
                f'<form method="post" action="/admin/resolve" class="inline">'
                f'<input type="hidden" name="feedback_id" value="{item.get("id")}">'
                f'<input type="hidden" name="status" value="{escape(status)}">'
                f'<input type="hidden" name="lang_filter" value="{escape(lang)}">'
                f'<input type="hidden" name="q" value="{escape(q)}">'
                f'<select name="resolved_lang" title="{t["langFixed"]}">{options}</select>'
                f'<button type="submit" class="btn ok">{t["resolve"]}</button>'
                f'</form>'
            )
        else:
            action = (
                f'<form method="post" action="/admin/resolve" class="inline">'
                f'<input type="hidden" name="feedback_id" value="{item.get("id")}">'
                f'<input type="hidden" name="reopen" value="1">'
                f'<input type="hidden" name="status" value="{escape(status)}">'
                f'<input type="hidden" name="lang_filter" value="{escape(lang)}">'
                f'<input type="hidden" name="q" value="{escape(q)}">'
                f'<button type="submit" class="btn">{t["reopen"]}</button>'
                f'</form>'
            )

        items_html.append(
            f'<div class="item{"" if is_open else " done"}">'
            f'<div class="head">{status_html}'
            f'<span class="lang">{flag} {code}</span>'
            f'<span class="when">{when}</span>'
            f'<span class="grow"></span>{wiki_html}{action}</div>'
            f'{comment_html}'
            f'<div class="q">{question}</div>'
            f'<details><summary>{t["context"]}</summary><div class="a">{answer}</div></details>'
            f'</div>'
        )

    body = "".join(items_html) or f'<div class="empty">{t["empty"]}</div>'

    def opt(value: str, current: str, label: str) -> str:
        return f'<option value="{value}"{" selected" if value == current else ""}>{label}</option>'

    import json as _json

    return f"""<!DOCTYPE html>
<html lang="{ui if ui in I18N else 'it'}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Admin · Wiki Assistant</title>
<link rel="icon" href="/img/favicon.png">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700&display=swap">
<style>
 *{{box-sizing:border-box}}
 body{{margin:0;background:#f3f5f6;font-family:'Montserrat',Helvetica,Arial,sans-serif;color:#323232}}
 header{{background:#323232;color:#fff;padding:12px 18px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}}
 .brand{{flex:1;min-width:140px}}
 .brand-t{{font-size:15px;font-weight:700;display:block}}
 .brand-s{{font-size:11px;opacity:.65;display:block;margin-top:1px}}
 .badge-admin{{background:#79CAF7;color:#0b2a3d;border-radius:20px;padding:3px 10px;font-size:10px;font-weight:700;letter-spacing:.5px;text-transform:uppercase}}
 .icon-btn{{background:rgba(255,255,255,.12);border:none;color:#fff;width:32px;height:32px;border-radius:50%;display:flex;align-items:center;justify-content:center;cursor:pointer;position:relative}}
 .icon-btn:hover{{background:rgba(255,255,255,.22)}}
 .icon-btn svg{{width:15px;height:15px}}
 .icon-btn a{{display:flex;align-items:center;justify-content:center;color:#fff}}
 .link-btn{{background:rgba(255,255,255,.12);color:#fff;text-decoration:none;padding:7px 13px;border-radius:22px;font-size:12.5px;font-weight:600}}
 .link-btn:hover{{background:rgba(255,255,255,.22)}}
 .who{{font-size:12px;opacity:.75}}
 select.ui-lang{{background:rgba(255,255,255,.12);color:#fff;border:none;border-radius:8px;padding:7px 8px;font-family:inherit;font-size:12px;font-weight:600;cursor:pointer}}
 select.ui-lang option{{background:#323232}}
 .wrap{{max-width:980px;margin:0 auto;padding:20px 16px 40px}}
 .lead{{font-size:13px;color:#5c6773;margin:0 0 14px}}
 .stat{{display:flex;gap:10px;margin-bottom:14px;flex-wrap:wrap}}
 .pill{{background:#fff;border-radius:14px;padding:11px 16px;box-shadow:0 1px 3px rgba(0,0,0,.06);font-size:12px;color:#5c6773}}
 .pill b{{font-size:19px;display:block;color:#323232;margin-top:2px}}
 form.bar{{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:14px;align-items:center}}
 form.bar select,form.bar input[type=search]{{background:#fff;border:1px solid #dbe2e8;border-radius:10px;padding:8px 10px;font-family:inherit;font-size:13px;color:#323232}}
 form.bar input[type=search]{{flex:1;min-width:160px}}
 .btn{{background:#f1f4f7;color:#323232;border:none;border-radius:8px;padding:7px 12px;font-family:inherit;font-size:12px;font-weight:600;cursor:pointer;text-decoration:none;display:inline-flex;align-items:center}}
 .btn:hover{{background:#e6ebf0}}
 .btn.ok{{background:#79CAF7;color:#fff}}
 .btn.ok:hover{{filter:brightness(.96)}}
 .item{{background:#fff;border-radius:14px;padding:14px 16px;margin-bottom:12px;box-shadow:0 1px 3px rgba(0,0,0,.06);border-left:4px solid #e5484d}}
 .item.done{{border-left-color:#1f8a4c;opacity:.78}}
 .head{{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin-bottom:8px}}
 .st{{font-size:10px;font-weight:700;text-transform:uppercase;letter-spacing:.4px;padding:3px 9px;border-radius:20px}}
 .st.open{{background:#fdecec;color:#c8342f}}
 .st.done{{background:#e8f6ee;color:#1f8a4c}}
 .lang{{font-size:11px;font-weight:700;color:#5c6773;background:#f1f4f7;border-radius:6px;padding:2px 7px}}
 .when{{font-size:11.5px;color:#8a9a95}}
 .grow{{flex:1}}
 .comment{{background:#fff7e8;border:1px solid #ffd9a3;color:#8a5a00;border-radius:10px;padding:10px 12px;font-weight:600;font-size:13.5px;margin-bottom:8px;line-height:1.45}}
 .q{{font-weight:700;font-size:14.5px;line-height:1.4;margin-bottom:6px}}
 details summary{{cursor:pointer;font-size:12.5px;color:#1f6fd0;font-weight:600;outline:none;margin-top:4px}}
 .a{{margin-top:8px;background:#f7f9fa;border-radius:10px;padding:10px 12px;font-size:12.5px;color:#4a5560;line-height:1.55;white-space:pre-wrap}}
 .inline{{display:inline-flex;gap:6px;align-items:center}}
 .inline select{{background:#fff;border:1px solid #dbe2e8;border-radius:8px;padding:5px 8px;font-family:inherit;font-size:12px;cursor:pointer}}
 .empty{{background:#fff;border-radius:14px;padding:34px;text-align:center;color:#6b7683;font-size:14px}}
 footer{{text-align:center;color:#8a9a95;font-size:11.5px;padding:12px 0 0}}
 /* pannelli */
 .panel{{position:fixed;inset:0;background:rgba(20,24,28,.55);display:none;align-items:center;justify-content:center;padding:16px;z-index:50}}
 .panel.open{{display:flex}}
 .panel-card{{background:#fff;border-radius:16px;width:100%;max-width:560px;max-height:82vh;display:flex;flex-direction:column;overflow:hidden;box-shadow:0 24px 60px rgba(0,0,0,.28)}}
 .panel-head{{display:flex;align-items:center;justify-content:space-between;padding:14px 18px;border-bottom:1px solid #eef1f3}}
 .panel-head b{{font-size:16px}}
 .panel-close{{background:#f1f4f7;border:none;width:32px;height:32px;border-radius:50%;font-size:19px;cursor:pointer}}
 .panel-body{{overflow-y:auto;padding:12px 18px 18px}}
 .rel{{padding:10px 0;border-bottom:1px solid #f0f2f4;font-size:13px}}
 .rel:last-child{{border-bottom:none}}
 .rel-date{{font-weight:700;color:#27695f}}
 .rel-count{{background:#5a9e46;color:#fff;border-radius:20px;padding:2px 9px;font-size:11px;font-weight:700;margin-left:6px}}
 .rel-item{{margin-top:6px;color:#3a4550;display:flex;gap:6px;align-items:baseline;flex-wrap:wrap}}
 .tag{{font-size:9.5px;font-weight:700;background:#f1f4f7;color:#5c6773;border-radius:6px;padding:1px 6px}}
 .sess{{padding:10px 0;border-bottom:1px solid #f0f2f4;font-size:13px}}
 .sess:last-child{{border-bottom:none}}
 .sess-q{{font-weight:600;color:#323232;line-height:1.4}}
 .sess-meta{{font-size:11.5px;color:#8a9a95;margin-top:3px}}
</style></head><body>
<header>
  <div class="brand">
    <span class="brand-t">Wiki Assistant</span>
    <span class="brand-s">{t["subtitle"]}</span>
  </div>
  <span class="badge-admin">Admin</span>
  <a class="icon-btn" href="{GITHUB_URL}" target="_blank" rel="noopener" title="GitHub"><svg viewBox="0 0 16 16" fill="currentColor"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg></a>
  <button class="icon-btn" id="btn-releases" title="{t["releases"]}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg></button>
  <button class="icon-btn" id="btn-sessions" title="{t["sessions"]}"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg></button>
  <select class="ui-lang" id="ui-lang">
    {opt("it", ui, "IT")}{opt("en", ui, "EN")}{opt("de", ui, "DE")}
  </select>
  <span class="who">{escape(user)}</span>
  <a class="link-btn" href="/admin/logout">{t["logout"]}</a>
  <a class="link-btn" href="/chat">{t["back"]}</a>
</header>
<div class="wrap">
 <p class="lead">{t["lead"]}</p>
 <div class="stat">
  <div class="pill">👍 {t["useful"]}<b>{up}</b></div>
  <div class="pill">👎 {t["total"]}<b>{down}</b></div>
  <div class="pill">🕓 {t["toReview"]}<b>{open_count}</b></div>
  <div class="pill">✅ {t["resolved"]}<b>{resolved_count}</b></div>
 </div>
 <form class="bar" method="get" action="/admin">
  <select name="status" onchange="this.form.submit()">
    {opt("open", status, t["fOpen"])}{opt("resolved", status, t["fResolved"])}{opt("all", status, t["fAll"])}
  </select>
  <select name="lang" onchange="this.form.submit()">
    {opt("all", lang, t["lAll"])}
    {opt("it", lang, "🇮🇹 IT")}{opt("en", lang, "🇬🇧 EN")}{opt("fr", lang, "🇫🇷 FR")}
    {opt("de", lang, "🇩🇪 DE")}{opt("nl", lang, "🇳🇱 NL")}
  </select>
  <input type="search" name="q" value="{escape(q)}" placeholder="{t["search"]}">
  <button class="btn" type="submit">{t["search"]}</button>
  <a class="btn" href="/admin/export.csv?status={escape(status)}&lang={escape(lang)}&q={escape(q)}">{t["csv"]}</a>
 </form>
 {body}
 <footer>{t["footer"]}</footer>
</div>

<div class="panel" id="panel-releases">
  <div class="panel-card">
    <div class="panel-head"><b>{t["releases"]}</b><button class="panel-close" data-close="panel-releases">&times;</button></div>
    <div class="panel-body" id="releases-body"></div>
  </div>
</div>
<div class="panel" id="panel-sessions">
  <div class="panel-card">
    <div class="panel-head"><b>{t["sessions"]}</b><button class="panel-close" data-close="panel-sessions">&times;</button></div>
    <div class="panel-body" id="sessions-body"></div>
  </div>
</div>

<script>
var T = {{
  noReleases: {_json.dumps(t["noReleases"])},
  noSessions: {_json.dumps(t["noSessions"])},
  exchanges: {_json.dumps(t["exchanges"])}
}};

function openPanel(id) {{ document.getElementById(id).classList.add('open'); }}
function closePanel(id) {{ document.getElementById(id).classList.remove('open'); }}
document.querySelectorAll('.panel-close').forEach(function (b) {{
  b.addEventListener('click', function () {{ closePanel(b.dataset.close); }});
}});
document.querySelectorAll('.panel').forEach(function (p) {{
  p.addEventListener('click', function (e) {{ if (e.target === p) p.classList.remove('open'); }});
}});

document.getElementById('ui-lang').addEventListener('change', function () {{
  document.cookie = 'wa_admin_lang=' + this.value + ';path=/;max-age=31536000;samesite=lax';
  location.reload();
}});

document.getElementById('btn-releases').addEventListener('click', function () {{
  openPanel('panel-releases');
  var body = document.getElementById('releases-body');
  if (body.dataset.loaded) return;
  fetch('/api/releases?limit=10').then(function (r) {{ return r.json(); }}).then(function (d) {{
    var list = d.releases || [];
    if (!list.length) {{ body.innerHTML = '<div class="rel">' + T.noReleases + '</div>'; return; }}
    var html = '';
    list.forEach(function (rel) {{
      var items = [].concat(rel.added || [], rel.updated || [], rel.removed || []);
      html += '<div class="rel"><span class="rel-date">' + rel.date + '</span><span class="rel-count">' + items.length + '</span>';
      items.slice(0, 12).forEach(function (it) {{
        html += '<div class="rel-item"><span class="tag">' + (it.space || '') + '</span>' + (it.title || '') + '</div>';
      }});
      html += '</div>';
    }});
    body.innerHTML = html;
    body.dataset.loaded = '1';
  }});
}});

document.getElementById('btn-sessions').addEventListener('click', function () {{
  openPanel('panel-sessions');
  var body = document.getElementById('sessions-body');
  if (body.dataset.loaded) return;
  fetch('/api/sessions?limit=30').then(function (r) {{ return r.json(); }}).then(function (d) {{
    var list = d.sessions || [];
    if (!list.length) {{ body.innerHTML = '<div class="sess">' + T.noSessions + '</div>'; return; }}
    var html = '';
    list.forEach(function (s) {{
      html += '<div class="sess"><div class="sess-q">' + (s.question || '—') + '</div>' +
              '<div class="sess-meta">' + s.when + ' · ' + s.exchanges + ' ' + T.exchanges + '</div></div>';
    }});
    body.innerHTML = html;
    body.dataset.loaded = '1';
  }});
}});
</script>
</body></html>"""
