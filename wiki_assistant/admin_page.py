"""Pagina del pannello admin (HTML server-side)."""

import re
from html import escape
from urllib.parse import urlencode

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
        "chat": "Vai alla chat",
        "invite": "Invita",
        "lead": "Feedback lasciati dagli utenti. Mostra quale pagina della wiki va migliorata: l'assistente non cambia da solo.",
        "useful": "Risposte utili",
        "total": "Feedback negativi",
        "toReview": "Da rivedere",
        "resolved": "Risolti",
        "fOpen": "Da rivedere",
        "fResolved": "Risolti",
        "fAll": "Tutti",
        "lAll": "Tutte le lingue",
        "clubAll": "Tutti i club",
        "resolverAll": "Risolto da: tutti",
        "search": "Cerca…",
        "filter": "Filtra",
        "csv": "Scarica CSV",
        "context": "Vedi contesto della risposta",
        "openWiki": "Apri la pagina wiki",
        "resolve": "Segna risolto",
        "reopen": "Riapri",
        "by": "da",
        "empty": "Nessun feedback con questi filtri. 🎉",
        "footer": "Le modifiche alla wiki vengono riprese dall'assistente entro ~30 minuti.",
        "langFixed": "Lingua sistemata",
    },
    "en": {
        "subtitle": "Nexxchange · internal panel",
        "logout": "Log out",
        "chat": "Go to chat",
        "invite": "Invite",
        "lead": "Feedback left by users. It shows which wiki page needs improvement: the assistant does not change by itself.",
        "useful": "Useful answers",
        "total": "Negative feedback",
        "toReview": "To review",
        "resolved": "Resolved",
        "fOpen": "To review",
        "fResolved": "Resolved",
        "fAll": "All",
        "lAll": "All languages",
        "clubAll": "All clubs",
        "resolverAll": "Resolved by: all",
        "search": "Search…",
        "filter": "Filter",
        "csv": "Download CSV",
        "context": "Show answer context",
        "openWiki": "Open wiki page",
        "resolve": "Mark as resolved",
        "reopen": "Reopen",
        "by": "by",
        "empty": "No feedback with these filters. 🎉",
        "footer": "Wiki changes are picked up by the assistant within ~30 minutes.",
        "langFixed": "Language fixed",
    },
    "de": {
        "subtitle": "Nexxchange · internes Panel",
        "logout": "Abmelden",
        "chat": "Zum Chat",
        "invite": "Einladen",
        "lead": "Nutzer-Feedback. Zeigt, welche Wiki-Seite verbessert werden muss: der Assistent ändert sich nicht von selbst.",
        "useful": "Hilfreiche Antworten",
        "total": "Negatives Feedback",
        "toReview": "Zu prüfen",
        "resolved": "Erledigt",
        "fOpen": "Zu prüfen",
        "fResolved": "Erledigt",
        "fAll": "Alle",
        "lAll": "Alle Sprachen",
        "clubAll": "Alle Clubs",
        "resolverAll": "Erledigt von: alle",
        "search": "Suchen…",
        "filter": "Filtern",
        "csv": "CSV herunterladen",
        "context": "Antwortkontext anzeigen",
        "openWiki": "Wiki-Seite öffnen",
        "resolve": "Als erledigt markieren",
        "reopen": "Wieder öffnen",
        "by": "von",
        "empty": "Kein Feedback mit diesen Filtern. 🎉",
        "footer": "Wiki-Änderungen werden vom Assistenten innerhalb von ~30 Minuten übernommen.",
        "langFixed": "Sprache korrigiert",
    },
    "fr": {
        "subtitle": "Nexxchange · panneau interne",
        "logout": "Déconnexion",
        "chat": "Aller au chat",
        "invite": "Inviter",
        "lead": "Retours laissés par les utilisateurs. Ils montrent quelle page du wiki doit être améliorée : l'assistant ne change pas tout seul.",
        "useful": "Réponses utiles",
        "total": "Retours négatifs",
        "toReview": "À vérifier",
        "resolved": "Résolus",
        "fOpen": "À vérifier",
        "fResolved": "Résolus",
        "fAll": "Tous",
        "lAll": "Toutes les langues",
        "clubAll": "Tous les clubs",
        "resolverAll": "Résolu par : tous",
        "search": "Rechercher…",
        "filter": "Filtrer",
        "csv": "Télécharger CSV",
        "context": "Voir le contexte de la réponse",
        "openWiki": "Ouvrir la page wiki",
        "resolve": "Marquer résolu",
        "reopen": "Réouvrir",
        "by": "par",
        "empty": "Aucun retour avec ces filtres. 🎉",
        "footer": "Les modifications du wiki sont prises en compte par l'assistant sous ~30 minutes.",
        "langFixed": "Langue corrigée",
    },
    "nl": {
        "subtitle": "Nexxchange · intern paneel",
        "logout": "Uitloggen",
        "chat": "Naar de chat",
        "invite": "Uitnodigen",
        "lead": "Feedback van gebruikers. Het laat zien welke wikipagina verbeterd moet worden: de assistent verandert niet vanzelf.",
        "useful": "Nuttige antwoorden",
        "total": "Negatieve feedback",
        "toReview": "Te bekijken",
        "resolved": "Opgelost",
        "fOpen": "Te bekijken",
        "fResolved": "Opgelost",
        "fAll": "Alle",
        "lAll": "Alle talen",
        "clubAll": "Alle clubs",
        "resolverAll": "Opgelost door: alle",
        "search": "Zoeken…",
        "filter": "Filteren",
        "csv": "CSV downloaden",
        "context": "Antwoordcontext bekijken",
        "openWiki": "Wikipagina openen",
        "resolve": "Als opgelost markeren",
        "reopen": "Heropenen",
        "by": "door",
        "empty": "Geen feedback met deze filters. 🎉",
        "footer": "Wijzigingen in de wiki worden binnen ~30 minuten door de assistent overgenomen.",
        "langFixed": "Taal gecorrigeerd",
    },
}


def extract_wiki_link(answer: str) -> str:
    """Primo link a una pagina Confluence citato nella risposta."""
    text = (answer or "").replace("&amp;", "&")
    match = re.search(
        r"https?://[^\s<>\"')]*atlassian\.net/wiki/[^\s<>\"')]+", text
    )
    if not match:
        match = re.search(r"https?://[^\s<>\"')]+", text)
    if not match:
        return ""
    # la punteggiatura a fine frase non fa parte dell'URL
    return match.group(0).rstrip('.,;:!?)]}>\'"')


def _lang(code: str) -> tuple[str, str]:
    return LANG_INFO.get((code or "")[:2], ("", (code or "?").upper()[:2]))


ADMIN_JS = r'''
(function () {
  'use strict';
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var A = window.anime;
  var doc = document.documentElement;
  var items = document.querySelectorAll('article.item');

  function reveal() { doc.classList.remove('anim-init'); }

  // ---------- lingua (fade prima del reload) ----------
  var langSelect = document.getElementById('ui-lang');
  if (langSelect) {
    langSelect.addEventListener('change', function () {
      document.cookie = 'wa_admin_lang=' + this.value + ';path=/;max-age=31536000;samesite=lax';
      if (A && A.animate && !reduce) {
        A.animate('body', {
          opacity: [1, 0], duration: 140, ease: 'inQuad',
          onComplete: function () { location.reload(); }
        });
        setTimeout(function () { location.reload(); }, 600);
      } else {
        location.reload();
      }
    });
  }

  // ---------- ricerca: clear animato + scorciatoie ----------
  var q = document.getElementById('q');
  var clearBtn = document.getElementById('q-clear');
  function syncClear() {
    if (!q || !clearBtn) return;
    var show = !!q.value;
    var was = clearBtn.classList.contains('show');
    clearBtn.classList.toggle('show', show);
    if (show && !was && A && A.animate && !reduce) {
      A.animate(clearBtn, { scale: [0.5, 1], opacity: [0, 1], duration: 260, ease: 'outBack(2)' });
    }
  }
  if (q && clearBtn) {
    syncClear();
    q.addEventListener('input', syncClear);
    clearBtn.addEventListener('click', function () {
      q.value = '';
      syncClear();
      q.focus();
    });
    document.addEventListener('keydown', function (e) {
      var tag = ((e.target && e.target.tagName) || '').toLowerCase();
      var typing = tag === 'input' || tag === 'textarea' || tag === 'select';
      if (e.key === '/' && !typing) {
        e.preventDefault();
        q.focus();
        q.select();
      } else if (e.key === 'Escape' && document.activeElement === q && q.value) {
        q.value = '';
        syncClear();
      }
    });
  }

  // ---------- contesto risposta: apertura morbida ----------
  document.querySelectorAll('details').forEach(function (d) {
    d.addEventListener('toggle', function () {
      var panel = d.querySelector('.a');
      if (!panel) return;
      if (d.open && A && A.animate && !reduce) {
        A.animate(panel, { opacity: [0, 1], y: [-6, 0], duration: 280, ease: 'outCubic' });
      }
    });
  });

  // ---------- invio filtri / risoluzione: feedback immediato ----------
  function submitNative(form) { HTMLFormElement.prototype.submit.call(form); }

  document.querySelectorAll('form.bar').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      if (!A || !A.animate || reduce) return;
      e.preventDefault();
      var done = false;
      function go() { if (done) return; done = true; submitNative(form); }
      try {
        A.animate(items, {
          opacity: [1, 0.2], y: [0, -6], duration: 160,
          delay: A.stagger(12), ease: 'inQuad', onComplete: go
        });
        setTimeout(go, 500);
      } catch (err) {
        go();
      }
    });
  });

  document.querySelectorAll('form.inline').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      var card = form.closest('article.item');
      if (!card || !A || !A.animate || reduce) return;
      e.preventDefault();
      var done = false;
      function go() { if (done) return; done = true; submitNative(form); }
      try {
        A.animate(card, {
          height: [card.offsetHeight, 0],
          opacity: [1, 0],
          marginBottom: [12, 0],
          paddingTop: [16, 0],
          paddingBottom: [16, 0],
          duration: 420,
          ease: A.spring({ bounce: 0.12, duration: 480 }),
          onComplete: go
        });
        setTimeout(go, 1100);
      } catch (err) {
        go();
      }
    });
  });

  // ---------- entrata della pagina ----------
  if (!A || !A.animate || reduce) {
    reveal();
    return;
  }

  try {
    var stagger = A.stagger;
    var stats = A.utils.$('.stat');

    var tl = A.createTimeline({ defaults: { ease: 'outQuad' } });
    tl.add('header', { opacity: [0, 1], y: [-20, 0], duration: 460, ease: 'outCubic' }, 0)
      .add('.info', { opacity: [0, 1], y: [10, 0], duration: 380 }, 80)
      .add(stats, { opacity: [0, 1], y: [16, 0], scale: [0.97, 1], duration: 460, delay: stagger(55, { from: 'center' }) }, 160)
      .add('.stat .ico', { opacity: [0, 1], scale: [0.45, 1], duration: 520, ease: 'outBack(2.2)', delay: stagger(55, { from: 'center' }) }, 250)
      .add('.bar', { opacity: [0, 1], y: [14, 0], duration: 400 }, 320)
      .add(items, { opacity: [0, 1], y: [20, 0], duration: 480, delay: stagger(55) }, 380)
      .add('footer', { opacity: [0, 1], duration: 340 }, 640);

    // numeri delle statistiche che salgono
    A.utils.$('[data-count]').forEach(function (el, i) {
      var target = parseInt(el.getAttribute('data-count'), 10) || 0;
      if (!target) return;
      var box = { v: 0 };
      A.animate(box, {
        v: target,
        duration: 1100,
        delay: 300 + i * 70,
        ease: 'outExpo',
        onUpdate: function () { el.textContent = String(Math.round(box.v)); },
        onComplete: function () { el.textContent = String(target); }
      });
    });

    // disegno dell'icona "aggiornamento" nel footer
    var footerIcon = document.querySelector('footer svg');
    if (footerIcon && A.svg && A.svg.createDrawable) {
      var drawable = A.svg.createDrawable(footerIcon);
      A.animate(drawable, { draw: ['0 0', '0 1'], duration: 950, delay: 700, ease: 'inOutQuad' });
    }
  } catch (err) {
    // se qualcosa va storto la pagina deve restare usabile
    console.warn('[admin] animazioni:', err);
  } finally {
    reveal();
  }
})();
'''


def render(
    *,
    user: str,
    ui: str,
    status: str,
    lang: str,
    q: str,
    data: dict,
    auto_lang: bool = False,
    chat_url: str = "/chat",
    slack_invite_url: str = "",
    club: str = "all",
    resolver: str = "all",
    club_options: list | None = None,
    resolver_options: list | None = None,
    db_error: bool = False,
    asset_version: str = "",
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
        code = escape(code)
        question = escape(item.get("question") or "")
        answer = escape(item.get("answer") or "")
        comment = escape(item.get("comment") or "")
        reporter = escape(item.get("reporter") or "")
        club = escape(item.get("club") or "")
        is_open = (item.get("status") or "open") != "resolved"
        resolved_lang = (item.get("resolved_lang") or "").upper()
        resolved_by = escape(item.get("resolved_by") or "")
        wiki_link = extract_wiki_link(item.get("answer") or "")

        if is_open:
            status_html = f'<span class="chip open">{t["toReview"]}</span>'
        else:
            extra = f' · {resolved_lang}' if resolved_lang else ""
            if resolved_by:
                extra += f' {t["by"]} {resolved_by}'
            status_html = (
                f'<span class="chip done">{t["resolved"]}'
                f'<span class="chip-extra">{escape(extra)}</span></span>'
            )

        comment_html = f'<div class="comment">💬 {comment}</div>' if comment else ""
        who_bits = " · ".join(x for x in (reporter, club) if x)
        who_html = (
            '<div class="reporter"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M20 21v-2a4 4 0 0 0-4-4H8a4 4 0 0 0-4 4v2"/><circle cx="12" cy="7" r="4"/></svg>'
            f'<span>{who_bits}</span></div>'
            if who_bits
            else ""
        )
        wiki_html = (
            f'<a class="btn ghost" href="{escape(wiki_link)}" target="_blank" rel="noopener">{t["openWiki"]}</a>'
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
                f'<input type="hidden" name="club_filter" value="{escape(club)}">'
                f'<input type="hidden" name="resolver_filter" value="{escape(resolver)}">'
                f'<select name="resolved_lang" title="{t["langFixed"]}" class="mini">{options}</select>'
                f'<button type="submit" class="btn primary">{t["resolve"]}</button>'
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
                f'<input type="hidden" name="club_filter" value="{escape(club)}">'
                f'<input type="hidden" name="resolver_filter" value="{escape(resolver)}">'
                f'<button type="submit" class="btn ghost">{t["reopen"]}</button>'
                f'</form>'
            )

        items_html.append(
            f'<article class="item{"" if is_open else " done"}">'
            f'<div class="item-head">'
            f'<div class="item-meta">{status_html}'
            f'<span class="lang">{flag} {code}</span>'
            f'<span class="when">{when}</span></div>'
            f'<div class="item-actions">{wiki_html}{action}</div>'
            f'</div>'
            f'{who_html}{comment_html}'
            f'<div class="q">{question}</div>'
            f'<details><summary>{t["context"]}</summary><div class="a">{answer}</div></details>'
            f'</article>'
        )

    body = "".join(items_html) or f'<div class="empty">{t["empty"]}</div>'

    def opt(value: str, current: str, label: str) -> str:
        return f'<option value="{value}"{" selected" if value == current else ""}>{label}</option>'

    initial = escape((user or "?")[:1].upper())
    csv_href = "/admin/export.csv?" + urlencode(
        {
            "status": status,
            "lang": lang,
            "q": q,
            "club": club,
            "resolver": resolver,
            "v": asset_version or "1",
        }
    )

    clubs_list = list(club_options or [])
    if club and club != "all" and club not in [c["name"] for c in clubs_list]:
        clubs_list.append({"name": club, "count": 0})
    club_html = "".join(
        f'<option value="{escape(c["name"])}"'
        f'{" selected" if c["name"] == club else ""}>'
        f'{escape(c["name"])} ({c["count"]})</option>'
        for c in clubs_list
    )

    resolvers_list = list(resolver_options or [])
    if resolver and resolver != "all" and resolver not in resolvers_list:
        resolvers_list.append(resolver)
    resolver_html = "".join(
        f'<option value="{escape(r)}"{" selected" if r == resolver else ""}>'
        f'{t["resolverAll"].split(":")[0]}: {escape(r)}</option>'
        for r in resolvers_list
    )
    invite_html = (
        f'<a class="hbtn ghost" href="{escape(slack_invite_url)}" target="_blank" '
        f'rel="noopener" title="Slack invite">{t["invite"]}</a>'
        if slack_invite_url
        else ""
    )
    error_banner = (
        '<div class="info err"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M10.29 3.86 1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/>'
        '<line x1="12" y1="9" x2="12" y2="13"/><line x1="12" y1="17" x2="12.01" y2="17"/></svg>'
        '<p>Non riesco a leggere i feedback in questo momento. Riprova tra poco: '
        'il resto del pannello funziona.</p></div>'
        if db_error
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="{ui if ui in I18N else 'it'}"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Admin · Wiki Assistant</title>
<link rel="icon" href="/img/favicon.png">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Montserrat:wght@400;500;600;700&display=swap">
<script>document.documentElement.classList.add('anim-init');</script>
<style>
 *{{box-sizing:border-box}}
 html{{background:#eef2f5}}
 body{{margin:0;min-height:100vh;font-family:'Montserrat',Helvetica,Arial,sans-serif;color:#2c3338;background:transparent}}
 .page-bg{{position:fixed;inset:0;background-image:url('/img/background.jpg');background-size:cover;background-position:center;opacity:.35;pointer-events:none;z-index:-1}}

 /* ---------- header ---------- */
 header{{position:sticky;top:0;z-index:20;background:#2f3337;color:#fff;display:flex;align-items:center;gap:10px;
        padding:11px 22px;box-shadow:0 1px 0 rgba(255,255,255,.07)}}
 .brand{{display:flex;flex-direction:column;line-height:1.15;min-width:0}}
 .brand-t{{font-size:15px;font-weight:700;letter-spacing:.1px}}
 .brand-s{{font-size:10.5px;font-weight:500;color:rgba(255,255,255,.55);margin-top:2px}}
 .badge-admin{{background:#79CAF7;color:#0b2a3d;border-radius:999px;padding:3px 10px;font-size:9.5px;font-weight:700;
               letter-spacing:.9px;text-transform:uppercase;margin-left:4px}}
 .actions{{margin-left:auto;display:flex;align-items:center;gap:8px}}
 .icon-btn{{width:34px;height:34px;border-radius:50%;background:rgba(255,255,255,.10);color:#fff;display:inline-flex;
            align-items:center;justify-content:center;text-decoration:none;transition:background .2s,transform .12s}}
 .icon-btn:hover{{background:rgba(255,255,255,.20)}}
 .icon-btn:active{{transform:scale(.94)}}
 .icon-btn svg{{width:16px;height:16px}}
 select.ui-lang{{height:34px;border:none;border-radius:999px;background:rgba(255,255,255,.10);color:#fff;font-family:inherit;
   font-size:11.5px;font-weight:700;letter-spacing:.5px;padding:0 28px 0 14px;cursor:pointer;appearance:none;
   background-image:url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='white' stroke-width='3'%3E%3Cpolyline points='6 9 12 15 18 9'/%3E%3C/svg%3E");
   background-repeat:no-repeat;background-position:right 11px center;background-size:9px;transition:background-color .2s}}
 select.ui-lang:hover{{background-color:rgba(255,255,255,.20)}}
 select.ui-lang option{{background:#2f3337;color:#fff}}
 .user{{display:flex;align-items:center;gap:8px;padding:0 4px}}
 .avatar{{width:28px;height:28px;border-radius:50%;background:#79CAF7;color:#0b2a3d;display:flex;align-items:center;
          justify-content:center;font-size:12px;font-weight:700}}
 .user-name{{font-size:12.5px;font-weight:500;color:rgba(255,255,255,.9)}}
 .hbtn{{height:34px;border-radius:999px;padding:0 15px;display:inline-flex;align-items:center;gap:7px;font-size:12.5px;
        font-weight:600;text-decoration:none;border:none;cursor:pointer;transition:filter .2s,background .2s,transform .12s}}
 .hbtn:active{{transform:scale(.97)}}
 .hbtn.primary{{background:#79CAF7;color:#0b2a3d}}
 .hbtn.primary:hover{{filter:brightness(.95)}}
 .hbtn.ghost{{background:rgba(255,255,255,.10);color:#fff}}
 .hbtn.ghost:hover{{background:rgba(255,255,255,.20)}}
 .hbtn svg{{width:13px;height:13px}}

 /* ---------- layout ---------- */
 .wrap{{max-width:1000px;margin:0 auto;padding:26px 20px 56px}}
 .info{{display:flex;gap:11px;align-items:flex-start;background:rgba(255,255,255,.86);border:1px solid #e6ecf1;
        border-radius:14px;padding:12px 15px;margin:0 0 16px;box-shadow:0 1px 2px rgba(20,30,40,.05)}}
 .info svg{{width:17px;height:17px;flex-shrink:0;color:#2b7fb8;margin-top:1px}}
 .info.err{{background:#fdecec;border-color:#f6d3d2}}
 .info.err svg{{color:#c8342f}}
 .info.err p{{color:#8f2f2b}}
 .info p{{margin:0;font-size:12.8px;line-height:1.55;color:#39434c;font-weight:500}}

 .stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(168px,1fr));gap:12px;margin-bottom:16px}}
 .stat{{background:#fff;border-radius:16px;padding:15px 17px;display:flex;align-items:center;gap:13px;
        box-shadow:0 1px 2px rgba(20,30,40,.06),0 6px 18px rgba(20,30,40,.04)}}
 .stat .ico{{width:40px;height:40px;border-radius:12px;display:flex;align-items:center;justify-content:center;font-size:18px;flex-shrink:0}}
 .stat .ico.up{{background:#e8f6ee}} .stat .ico.down{{background:#fdecec}}
 .stat .ico.open{{background:#fff5e3}} .stat .ico.done{{background:#e8f6ee}}
 .stat .num{{font-size:21px;font-weight:700;line-height:1.1}}
 .stat .lbl{{font-size:11px;font-weight:500;color:#7b8794;margin-top:2px}}

 .bar{{background:#fff;border-radius:16px;padding:11px;display:flex;gap:9px;flex-wrap:wrap;align-items:center;
       margin-bottom:16px;box-shadow:0 1px 2px rgba(20,30,40,.06),0 6px 18px rgba(20,30,40,.04)}}
 .bar select,.bar input{{height:36px;border:1px solid #e3e8ee;border-radius:10px;background:#fff;font-family:inherit;
       font-size:12.5px;color:#2c3338;padding:0 11px;transition:border-color .2s,box-shadow .2s}}
 .bar select{{cursor:pointer;padding-right:24px;appearance:none;
   background-image:url("data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%237b8794' stroke-width='3'%3E%3Cpolyline points='6 9 12 15 18 9'/%3E%3C/svg%3E");
   background-repeat:no-repeat;background-position:right 8px center;background-size:9px}}
 .search-wrap{{position:relative;flex:1;min-width:170px;display:flex;align-items:center}}
 .search-wrap svg{{position:absolute;left:12px;width:15px;height:15px;color:#9aa7b2;pointer-events:none}}
 .search-wrap input{{width:100%;padding-left:35px}}
 .search-clear{{position:absolute;right:8px;width:22px;height:22px;border:none;border-radius:50%;background:#eef2f5;
   color:#5b6b78;font-size:13px;line-height:1;cursor:pointer;display:none;align-items:center;justify-content:center}}
 .search-clear.show{{display:flex}}
 .search-clear:hover{{background:#e2e8ee}}
 .bar select:focus,.bar input:focus{{outline:none;border-color:#79CAF7;box-shadow:0 0 0 3px rgba(121,202,247,.22)}}
 .btn{{height:36px;border-radius:10px;padding:0 14px;display:inline-flex;align-items:center;justify-content:center;gap:6px;
       font-family:inherit;font-size:12.5px;font-weight:600;text-decoration:none;border:none;cursor:pointer;
       white-space:nowrap;transition:background .2s,filter .2s,transform .12s}}
 .btn:active{{transform:scale(.98)}}
 .btn.primary{{background:#79CAF7;color:#0b2a3d}}
 .btn.primary:hover{{filter:brightness(.95)}}
 .btn.ghost{{background:#f2f5f8;color:#3b464f}}
 .btn.ghost:hover{{background:#e8edf2}}
 .btn.mini{{height:32px;font-size:12px;padding:0 12px}}
 .bar .spacer{{flex:1}}
 .bar .filters{{display:flex;gap:8px;flex-wrap:wrap}}
 .bar .filters select{{max-width:200px;text-overflow:ellipsis}}

 /* ---------- feedback cards ---------- */
 .item{{background:#fff;border-radius:16px;padding:16px 18px;margin-bottom:12px;border-left:4px solid #e5484d;
        box-shadow:0 1px 2px rgba(20,30,40,.06),0 6px 18px rgba(20,30,40,.04);
        transition:box-shadow .2s ease,transform .2s ease}}
 .item:hover{{box-shadow:0 4px 10px rgba(20,30,40,.08),0 14px 30px rgba(20,30,40,.06);transform:translateY(-1px)}}
 .item.done{{border-left-color:#28a35c;background:#fbfdfc}}
 .item-head{{display:flex;align-items:flex-start;gap:10px;flex-wrap:wrap;margin-bottom:10px}}
 .item-meta{{display:flex;align-items:center;gap:7px;flex-wrap:wrap}}
 .item-actions{{margin-left:auto;display:flex;align-items:center;gap:7px;flex-wrap:wrap}}
 .chip{{font-size:9.5px;font-weight:700;text-transform:uppercase;letter-spacing:.5px;padding:4px 10px;border-radius:999px}}
 .chip.open{{background:#fdecec;color:#c8342f}}
 .chip.done{{background:#e8f6ee;color:#1f8a4c}}
 .chip-extra{{text-transform:none;letter-spacing:0;font-weight:600;opacity:.9}}
 .lang{{font-size:10.5px;font-weight:700;color:#54606a;background:#f2f5f8;border-radius:7px;padding:3px 8px}}
 .when{{font-size:11px;color:#8d99a4;font-weight:500}}
 .reporter{{display:flex;align-items:center;gap:6px;font-size:11.5px;font-weight:600;color:#5b6b78;
            background:#f2f5f8;border-radius:8px;padding:4px 9px;margin-bottom:8px;width:fit-content}}
 .reporter svg{{width:12px;height:12px;opacity:.7;flex-shrink:0}}
 .comment{{background:#fff8ea;border:1px solid #ffe0b3;color:#8a5a00;border-radius:12px;padding:11px 13px;
           font-weight:600;font-size:13px;line-height:1.5;margin-bottom:10px;overflow-wrap:anywhere}}
 .q{{font-weight:700;font-size:14.5px;line-height:1.45;color:#22292e;overflow-wrap:anywhere}}
 details summary{{cursor:pointer;font-size:12px;color:#5b6b78;font-weight:600;outline:none;margin-top:8px;
                  list-style:none;display:inline-flex;align-items:center;gap:5px}}
 details summary::-webkit-details-marker{{display:none}}
 details summary:before{{content:"▸";font-size:11px;color:#9aa7b2;transition:transform .2s}}
 details[open] summary:before{{transform:rotate(90deg)}}
 .a{{margin-top:9px;background:#f6f8fa;border-radius:12px;padding:12px 14px;font-size:12.5px;color:#4b5862;
     line-height:1.6;white-space:pre-wrap;overflow-wrap:anywhere}}
 .inline{{display:inline-flex;gap:7px;align-items:center}}
 select.mini{{height:32px;border:1px solid #e3e8ee;border-radius:9px;background:#fff;font-family:inherit;font-size:12px;
   color:#2c3338;padding:0 9px;cursor:pointer}}
 .empty{{background:#fff;border-radius:16px;padding:44px 20px;text-align:center;color:#7b8794;font-size:13.5px;
         box-shadow:0 1px 2px rgba(20,30,40,.06)}}
 footer{{display:flex;align-items:center;justify-content:center;gap:7px;color:#55606b;font-size:11.5px;
          font-weight:500;padding:20px 0 0}}
 footer svg{{width:13px;height:13px;opacity:.65;flex-shrink:0}}

 @media(max-width:720px){{
   header{{flex-wrap:wrap;padding:10px 14px;gap:9px}}
   .badge-admin{{margin-left:auto}}
   .actions{{width:100%;justify-content:space-between;gap:6px}}
   .user{{display:none}}
   .hbtn{{padding:0 13px}}
   .wrap{{padding:18px 13px 40px}}
   .stats{{grid-template-columns:1fr 1fr;gap:9px}}
   .stat{{padding:12px 13px;gap:10px}}
   .stat .ico{{width:34px;height:34px;font-size:15px}}
   .stat .num{{font-size:19px}}
   .stat .lbl{{font-size:10.5px}}
   .bar{{display:grid;grid-template-columns:1fr 1fr;gap:8px;padding:10px}}
   .bar .filters{{grid-column:1 / -1;display:grid;grid-template-columns:1fr 1fr;gap:8px}}
   .bar .filters select{{width:100%;max-width:none}}
   .bar select{{width:100%}}
   .search-wrap{{grid-column:1 / -1}}
   .search-wrap input{{min-width:0}}
   .bar .btn.primary{{width:100%}}
   .bar .spacer{{display:none}}
   .item{{padding:14px}}
   .item-actions{{margin-left:0;width:100%;display:grid;grid-template-columns:1fr;gap:8px}}
   .item-actions > .btn{{width:100%}}
   .item-actions .inline{{display:grid;grid-template-columns:auto 1fr;gap:8px}}
   .item-actions .inline .btn{{width:100%}}
 }}
 a:focus-visible,button:focus-visible,select:focus-visible,input:focus-visible{{outline:2px solid #56b9f1;outline-offset:2px}}
 .anim-init header,.anim-init .info,.anim-init .stat,.anim-init .bar,
 .anim-init article.item,.anim-init footer{{opacity:0}}
 @media (prefers-reduced-motion: reduce){{.anim-init header,.anim-init .info,.anim-init .stat,
   .anim-init .bar,.anim-init article.item,.anim-init footer{{opacity:1!important}}}}
 @media (prefers-reduced-motion: reduce){{*{{animation:none!important;transition:none!important}}}}
</style></head><body>
<div class="page-bg"></div>

<header>
  <div class="brand">
    <span class="brand-t">Wiki Assistant</span>
    <span class="brand-s">{t["subtitle"]}</span>
  </div>
  <span class="badge-admin">Admin</span>
  <div class="actions">
    {invite_html}
    <a class="icon-btn" href="{GITHUB_URL}" target="_blank" rel="noopener" title="GitHub">
      <svg viewBox="0 0 16 16" fill="currentColor"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg>
    </a>
    <select class="ui-lang" id="ui-lang" aria-label="Language">
      {opt("auto", "auto" if auto_lang else ui, "Auto")}{opt("it", "auto" if auto_lang else ui, "IT")}{opt("en", "auto" if auto_lang else ui, "EN")}{opt("fr", "auto" if auto_lang else ui, "FR")}{opt("de", "auto" if auto_lang else ui, "DE")}{opt("nl", "auto" if auto_lang else ui, "NL")}
    </select>
    <span class="user"><span class="avatar">{initial}</span><span class="user-name">{escape(user)}</span></span>
    <a class="hbtn primary" href="{escape(chat_url)}" target="_blank" rel="noopener">{t["chat"]}
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round"><line x1="5" y1="12" x2="19" y2="12"/><polyline points="12 5 19 12 12 19"/></svg>
    </a>
    <a class="hbtn ghost" href="/admin/logout">{t["logout"]}</a>
  </div>
</header>

<main class="wrap">
  {error_banner}
  <div class="info">
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/><line x1="12" y1="8" x2="12.01" y2="8"/></svg>
    <p>{t["lead"]}</p>
  </div>

  <section class="stats">
    <div class="stat"><div class="ico up">👍</div><div><div class="num" data-count="{up}">{up}</div><div class="lbl">{t["useful"]}</div></div></div>
    <div class="stat"><div class="ico down">👎</div><div><div class="num" data-count="{down}">{down}</div><div class="lbl">{t["total"]}</div></div></div>
    <div class="stat"><div class="ico open">🕓</div><div><div class="num" data-count="{open_count}">{open_count}</div><div class="lbl">{t["toReview"]}</div></div></div>
    <div class="stat"><div class="ico done">✅</div><div><div class="num" data-count="{resolved_count}">{resolved_count}</div><div class="lbl">{t["resolved"]}</div></div></div>
  </section>

  <form class="bar" method="get" action="/admin">
    <div class="filters">
      <select name="status" onchange="this.form.requestSubmit()">
        {opt("open", status, t["fOpen"])}{opt("resolved", status, t["fResolved"])}{opt("all", status, t["fAll"])}
      </select>
      <select name="lang" onchange="this.form.requestSubmit()">
        {opt("all", lang, t["lAll"])}
        {opt("it", lang, "🇮🇹 IT")}{opt("en", lang, "🇬🇧 EN")}{opt("fr", lang, "🇫🇷 FR")}
        {opt("de", lang, "🇩🇪 DE")}{opt("nl", lang, "🇳🇱 NL")}
      </select>
      <select name="club" onchange="this.form.requestSubmit()">
        {opt("all", club, t["clubAll"])}{club_html}
      </select>
      <select name="resolver" onchange="this.form.requestSubmit()">
        {opt("all", resolver, t["resolverAll"])}{resolver_html}
      </select>
    </div>
    <div class="search-wrap">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>
      <input type="search" id="q" name="q" value="{escape(q)}" placeholder="{t["search"]}">
      <button type="button" class="search-clear" id="q-clear" aria-label="Clear">&times;</button>
    </div>
    <button class="btn primary" type="submit">{t["filter"]}</button>
    <span class="spacer"></span>
    <a class="btn ghost" href="{escape(csv_href)}">{t["csv"]}</a>
  </form>

  {body}
  <footer>
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="23 4 23 10 17 10"/><path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/></svg>
    <span>{t["footer"]}</span>
  </footer>
</main>

<script src="/static/anime.umd.min.js?v={escape(asset_version)}"></script>
<script>{ADMIN_JS}</script>
</body></html>"""
