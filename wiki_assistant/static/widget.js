(function () {
  var AGENT_ID = 'golfsuite-wiki-assistant';
  var BASE_URL = window.location.origin;
  var MAX_RETRIES = 2;
  var RETRY_DELAY = 2500;
  var STORAGE_SESSIONS = 'ws_sessions';
  var STORAGE_CURRENT = 'ws_current';
  var STORAGE_PREFIX = 'ws_conv_';
  var loading = false;
  var panelsOpen = false;

  function safeSet(key, val) { try { localStorage.setItem(key, val); return true; } catch (e) { return false; } }
  function safeRemove(key) { try { localStorage.removeItem(key); } catch (e) {} }

  // ---------------------------------------------------------------------
  // Lingua: default dal browser, modificabile dall'utente e memorizzata.
  // ---------------------------------------------------------------------
  var LANGS = ['auto', 'it', 'en', 'fr', 'de', 'nl'];
  var I18N = {
    it: {
      welcome: 'Ciao! Sono Wiki Assistant di GolfSuite. Come posso aiutarti oggi?',
      placeholder: 'Scrivi una domanda...',
      typing: 'Sto scrivendo...',
      newChat: '+ Nuova chat',
      copy: 'Copia',
      copied: 'Copiato!',
      error: 'Errore di connessione. Riprova.',
      empty: 'Scusa, non ho trovato informazioni. Prova a riformulare.',
      updated: '📚 Wiki aggiornato: le nuove informazioni sono già attive',
      news: 'Note di rilascio',
      newsEmpty: 'Nessun aggiornamento recente.',
      newsAdded: 'nuova',
      newsUpdated: 'aggiornata',
      newsRemoved: 'rimossa',
      newsLatest: 'Più recente',
      voteThanks: 'Grazie per il feedback!',
      update: 'Nuova versione disponibile',
      commentAsk: 'Cosa manca o cosa non torna? (facoltativo)',
      commentSend: 'Invia',
      commentCancel: 'Annulla',
      nameAsk: 'Il tuo nome (facoltativo)',
      clubAsk: 'Club (facoltativo)'
    },
    en: {
      welcome: "Hi! I'm the GolfSuite Wiki Assistant. How can I help you today?",
      placeholder: 'Ask a question...',
      typing: 'Typing...',
      newChat: '+ New chat',
      copy: 'Copy',
      copied: 'Copied!',
      error: 'Connection error. Please try again.',
      empty: "Sorry, I couldn't find that. Try rephrasing.",
      updated: "📚 Wiki updated: the new information is already live",
      news: "Release notes",
      newsEmpty: "No recent updates.",
      newsAdded: "new",
      newsUpdated: "updated",
      newsRemoved: "removed",
      newsLatest: "Latest",
      voteThanks: "Thanks for the feedback!",
      update: "New version available",
      commentAsk: "What is missing or wrong? (optional)",
      commentSend: "Send",
      commentCancel: "Cancel",
      nameAsk: "Your name (optional)",
      clubAsk: "Club (optional)"
    },
    fr: {
      welcome: "Bonjour ! Je suis l'assistant Wiki de GolfSuite. Comment puis-je vous aider ?",
      placeholder: 'Posez une question...',
      typing: "En train d'écrire...",
      newChat: '+ Nouvelle discussion',
      copy: 'Copier',
      copied: 'Copié !',
      error: 'Erreur de connexion. Réessayez.',
      empty: "Désolé, je n'ai rien trouvé. Essayez de reformuler.",
      updated: "📚 Wiki mis à jour : les nouvelles informations sont déjà actives",
      news: "Notes de version",
      newsEmpty: "Aucune mise à jour récente.",
      newsAdded: "nouvelle",
      newsUpdated: "mise à jour",
      newsRemoved: "supprimée",
      newsLatest: "Plus récent",
      voteThanks: "Merci pour votre retour !",
      update: "Nouvelle version disponible",
      commentAsk: "Que manque-t-il ou que ne va pas ? (facultatif)",
      commentSend: "Envoyer",
      commentCancel: "Annuler",
      nameAsk: "Votre nom (facultatif)",
      clubAsk: "Club (facultatif)"
    },
    de: {
      welcome: 'Hallo! Ich bin der GolfSuite Wiki-Assistent. Wie kann ich Ihnen helfen?',
      placeholder: 'Stellen Sie eine Frage...',
      typing: 'Schreibe...',
      newChat: '+ Neuer Chat',
      copy: 'Kopieren',
      copied: 'Kopiert!',
      error: 'Verbindungsfehler. Bitte erneut versuchen.',
      empty: 'Entschuldigung, ich habe nichts gefunden. Bitte umformulieren.',
      updated: '📚 Wiki aktualisiert: die neuen Informationen sind bereits aktiv',
      news: 'Versionshinweise',
      newsEmpty: 'Keine neuen Updates.',
      newsAdded: 'neu',
      newsUpdated: 'aktualisiert',
      newsRemoved: 'entfernt',
      newsLatest: 'Neueste',
      voteThanks: 'Danke für das Feedback!',
      update: 'Neue Version verfügbar',
      commentAsk: 'Was fehlt oder stimmt nicht? (optional)',
      commentSend: 'Senden',
      commentCancel: 'Abbrechen',
      nameAsk: 'Ihr Name (optional)',
      clubAsk: 'Club (optional)'
    },
    nl: {
      welcome: 'Hallo! Ik ben de GolfSuite Wiki-assistent. Waarmee kan ik u helpen?',
      placeholder: 'Stel een vraag...',
      typing: 'Bezig met typen...',
      newChat: '+ Nieuwe chat',
      copy: 'Kopiëren',
      copied: 'Gekopieerd!',
      error: 'Verbindingsfout. Probeer het opnieuw.',
      empty: 'Sorry, ik heb niets gevonden. Probeer het anders te formuleren.',
      updated: '📚 Wiki bijgewerkt: de nieuwe informatie is al actief',
      news: 'Release notes',
      newsEmpty: 'Geen recente updates.',
      newsAdded: 'nieuw',
      newsUpdated: 'bijgewerkt',
      newsRemoved: 'verwijderd',
      newsLatest: 'Nieuwste',
      voteThanks: 'Bedankt voor je feedback!',
      update: 'Nieuwe versie beschikbaar',
      commentAsk: 'Wat ontbreekt of klopt niet? (optioneel)',
      commentSend: 'Verstuur',
      commentCancel: 'Annuleren',
      nameAsk: 'Je naam (optioneel)',
      clubAsk: 'Club (optioneel)'
    }
  };

  function detectLang() {
    var stored = '';
    try {
      // Una tantum: chi aveva una lingua salvata dalle versioni precedenti
      // torna su Auto (poi puo' sceglierne una quando vuole).
      if (localStorage.getItem('ws_lang_v') !== '2') {
        localStorage.removeItem('ws_lang');
        localStorage.setItem('ws_lang_v', '2');
      }
      stored = localStorage.getItem('ws_lang') || '';
    } catch (e) {}
    if (stored === 'auto') return 'auto';
    if (I18N[stored]) return stored;
    // Default: Auto (interfaccia nella lingua del browser, risposte nella
    // lingua della domanda). L'utente puo' forzare una lingua dal menu.
    return 'auto';
  }

  var Lang = detectLang();

  // "Auto": l'interfaccia segue il browser, le risposte seguono la lingua
  // della domanda (nessuna lingua forzata all'agente).
  function uiLang() {
    if (Lang !== 'auto') return Lang;
    var nav = (navigator.language || 'en').toLowerCase().slice(0, 2);
    return I18N[nav] ? nav : 'en';
  }

  function T(key) {
    return (I18N[uiLang()] || I18N.en)[key];
  }

  function welcomeHtml() {
    return '<div class="m bot">' + T('welcome') + '</div>';
  }

  function applyLang(code) {
    Lang = (code === 'auto' || I18N[code]) ? code : 'it';
    safeSet('ws_lang', Lang);

    var inp = document.getElementById('ws-inp-field');
    if (inp) inp.placeholder = T('placeholder');

    var typing = document.querySelector('#ws-typing .t');
    if (typing) typing.textContent = T('typing');

    var nb = document.getElementById('ws-new-btn');
    if (nb) nb.textContent = T('newChat');

    var sel = document.getElementById('ws-lang');
    if (sel) sel.value = Lang;

    if (document.getElementById('ws-news')) renderNews();

    // se la conversazione è ancora vuota, traduci anche il messaggio di benvenuto
    var body = document.getElementById('ws-body');
    if (body && !Store.getCurId() && body.children.length === 1) {
      var only = body.firstElementChild;
      if (only && only.classList && only.classList.contains('bot')) {
        // widget usa "m bot", la pagina intera usa "msg bot"
        body.innerHTML = '<div class="' + only.className + '">' + T('welcome') + '</div>';
      }
    }
  }


  var Store = {
    getAll: function () { try { return JSON.parse(localStorage.getItem(STORAGE_SESSIONS)) || []; } catch (e) { return []; } },
    saveAll: function (l) { safeSet(STORAGE_SESSIONS, JSON.stringify(l)); },
    getCurId: function () { return localStorage.getItem(STORAGE_CURRENT) || ''; },
    setCurId: function (id) { if (id) safeSet(STORAGE_CURRENT, id); else safeRemove(STORAGE_CURRENT); },
    addSession: function (id, preview) {
      var list = this.getAll();
      list = list.filter(function (s) { return s.id !== id; });
      list.unshift({ id: id, name: '', preview: preview.substring(0, 100), ts: Date.now() });
      if (list.length > 50) list = list.slice(0, 50);
      this.saveAll(list);
    },
    renameSession: function (id, name) { var list = this.getAll(); for (var i = 0; i < list.length; i++) { if (list[i].id === id) { list[i].name = name; break; } } this.saveAll(list); },
    removeSession: function (id) {
      this.saveAll(this.getAll().filter(function (s) { return s.id !== id; }));
      safeRemove(STORAGE_PREFIX + id);
      if (this.getCurId() === id) this.setCurId('');
    },
    getConv: function (id) { try { return JSON.parse(localStorage.getItem(STORAGE_PREFIX + id)) || []; } catch (e) { return []; } },
    saveConv: function (id, m) { safeSet(STORAGE_PREFIX + id, JSON.stringify(m)); },
    addMsgToConv: function (id, role, text, ts) {
      var msgs = this.getConv(id);
      msgs.push({ role: role, text: text, ts: ts || Date.now() });
      if (msgs.length > 200) msgs = msgs.slice(-200);
      this.saveConv(id, msgs);
    }
  };

  function init() {
    var link = document.createElement('link');
    link.rel = 'stylesheet'; link.href = BASE_URL + '/static/widget.css';
    document.head.appendChild(link);

    var font = document.createElement('link');
    font.rel = 'stylesheet'; font.href = 'https://fonts.googleapis.com/css2?family=Montserrat:wght@400;600;700&display=swap';
    document.head.appendChild(font);

    if (document.getElementById('ws-body')) {
      initFullPage();
    } else {
      initWidget();
    }
  }

  function initFullPage() {
    bindEvents('full');
    applyLang(Lang);
    loadSessionFromStorage();
    watchKnowledgeBase();
    watchVersion();
  }

  function initWidget() {
    if (document.getElementById('ws-chat-widget')) return;
    var w = document.createElement('div');
    w.id = 'ws-chat-widget';
    w.innerHTML =
      '<button id="ws-btn" aria-label="Apri assistente"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg></button>' +
      '<div id="ws-chat">' +
      '<div id="ws-hdr"><div id="ws-hdr-i"><span id="ws-hdr-t">Wiki Assistant</span><span id="ws-hdr-s">Nexxchange</span></div>' +
      '<button id="ws-news-btn" aria-label="Novita"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"/><path d="M13.73 21a2 2 0 0 1-3.46 0"/></svg><span id="ws-news-badge"></span></button>' +
      '<a id="ws-gh-btn" class="ws-gh-btn" href="https://github.com/henry8913/Wiki_Assistant_for_Nexxchange" target="_blank" rel="noopener" aria-label="Codice su GitHub"><svg viewBox="0 0 16 16" fill="currentColor" aria-hidden="true"><path d="M8 0C3.58 0 0 3.58 0 8c0 3.54 2.29 6.53 5.47 7.59.4.07.55-.17.55-.38 0-.19-.01-.82-.01-1.49-2.01.37-2.53-.49-2.69-.94-.09-.23-.48-.94-.82-1.13-.28-.15-.68-.52-.01-.53.63-.01 1.08.58 1.23.82.72 1.21 1.87.87 2.33.66.07-.52.28-.87.51-1.07-1.78-.2-3.64-.89-3.64-3.95 0-.87.31-1.59.82-2.15-.08-.2-.36-1.02.08-2.12 0 0 .67-.21 2.2.82.64-.18 1.32-.27 2-.27.68 0 1.36.09 2 .27 1.53-1.04 2.2-.82 2.2-.82.44 1.1.16 1.92.08 2.12.51.56.82 1.27.82 2.15 0 3.07-1.87 3.75-3.65 3.95.29.25.54.73.54 1.48 0 1.07-.01 1.93-.01 2.2 0 .21.15.46.55.38A8.013 8.013 0 0016 8c0-4.42-3.58-8-8-8z"/></svg></a>' +
      '<select id="ws-lang" aria-label="Language">' +
      LANGS.map(function (l) { return '<option value="' + l + '">' + l.toUpperCase() + '</option>'; }).join('') +
      '</select>' +
      '<button id="ws-hdr-btn" aria-label="Sessioni"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"/><polyline points="12 6 12 12 16 14"/></svg></button>' +
      '<button id="ws-close-btn" aria-label="Chiudi" style="background:rgba(255,255,255,.12);border:none;color:#fff;width:30px;height:30px;border-radius:50%;cursor:pointer;display:flex;align-items:center;justify-content:center;font-size:16px">&times;</button></div>' +
      '<div id="ws-panel"><button id="ws-new-btn">+ Nuova chat</button><div id="ws-sess-list"></div></div>' +
      '<div id="ws-body">' + welcomeHtml() + '</div>' +
      '<div id="ws-typing"><span class="d"></span><span class="d"></span><span class="d"></span><span class="t">Sto scrivendo...</span></div>' +
      '<div id="ws-err"></div>' +
      '<div id="ws-inp"><input id="ws-inp-field" type="text" placeholder="Scrivi una domanda..." autocomplete="off"><button id="ws-send-btn" aria-label="Invia"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="22" y1="2" x2="11" y2="13"/><polygon points="22 2 15 22 11 13 2 9 22 2"/></svg></button></div>' +
      '</div>';
    document.body.appendChild(w);
    bindEvents('widget');
    applyLang(Lang);
    loadSessionFromStorage();
    watchKnowledgeBase();
    watchVersion();
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && document.getElementById('ws-chat').classList.contains('open')) closeChat(); });
    document.addEventListener('click', function (e) { var chat = document.getElementById('ws-chat'), btn = document.getElementById('ws-btn'); if (chat.classList.contains('open') && !chat.contains(e.target) && e.target !== btn && !btn.contains(e.target)) closeChat(); });
  }

  function bindEvents(mode) {
    document.getElementById('ws-inp-field').addEventListener('keydown', function (e) { if (e.key === 'Enter') send(); });
    document.getElementById('ws-send-btn').addEventListener('click', send);
    document.getElementById('ws-new-btn').addEventListener('click', function (e) { e.stopPropagation(); newChat(); });
    document.getElementById('ws-hdr-btn').addEventListener('click', function (e) { e.stopPropagation(); togglePanel(); });
    var newsBtn = document.getElementById('ws-news-btn');
    if (newsBtn) newsBtn.addEventListener('click', function (e) { e.stopPropagation(); openNews(); });
    var newsClose = document.getElementById('ws-news-close');
    if (newsClose) newsClose.addEventListener('click', closeNews);
    var langSelect = document.getElementById('ws-lang');
    if (langSelect) {
      langSelect.addEventListener('change', function () { applyLang(this.value); });
    }
    if (mode === 'widget') {
      document.getElementById('ws-btn').addEventListener('click', toggle);
      document.getElementById('ws-close-btn').addEventListener('click', toggle);
    }
  }

  function loadSessionFromStorage() {
    var sid = Store.getCurId();
    if (!sid) {
      var all = Store.getAll();
      if (all.length) { sid = all[0].id; Store.setCurId(sid); }
    }
    if (sid) {
      var msgs = Store.getConv(sid);
      if (msgs.length > 0) {
        var body = document.getElementById('ws-body');
        body.innerHTML = '';
        for (var i = 0; i < msgs.length; i++) {
          body.appendChild(renderMsg(msgs[i].role, msgs[i].text, msgs[i].ts));
        }
        if (body.lastChild) body.lastChild.scrollIntoView({ block: 'start' });
      }
    }
  }

  function closeChat() {
    document.getElementById('ws-chat').classList.remove('open');
    document.getElementById('ws-panel').classList.remove('open');
    panelsOpen = false;
  }

  function toggle() {
    var chat = document.getElementById('ws-chat');
    chat.classList.toggle('open');
    if (chat.classList.contains('open')) { renderSessions(); setTimeout(function () { document.getElementById('ws-inp-field').focus(); }, 300); }
    else { document.getElementById('ws-panel').classList.remove('open'); panelsOpen = false; }
  }

  function togglePanel() {
    panelsOpen = !panelsOpen;
    document.getElementById('ws-panel').classList.toggle('open', panelsOpen);
    if (panelsOpen) renderSessions();
  }

  function renderSessions() {
    var list = Store.getAll(), el = document.getElementById('ws-sess-list'), cur = Store.getCurId();
    if (!list.length) { el.innerHTML = '<div style="padding:16px;text-align:center;color:#999;font-size:12px">Nessuna conversazione</div>'; return; }
    var html = '';
    for (var i = 0; i < list.length; i++) {
      var s = list[i], active = s.id === cur ? ' active' : '', label = s.name || s.preview;
      var d = new Date(s.ts), ds = d.toLocaleDateString('it-IT', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' });
      html += '<div class="sess-item' + active + '" data-id="' + s.id + '"><div class="sess-item-i"><div class="sess-item-p" data-switch="1">' + escHtml(label) + '</div><div class="sess-item-t">' + ds + '</div></div><button class="sess-rename" data-rename="' + s.id + '" aria-label="Rinomina">✎</button><button class="sess-del" data-del="' + s.id + '" aria-label="Elimina">&times;</button></div>';
    }
    el.innerHTML = html;
    el.querySelectorAll('[data-switch]').forEach(function (item) { item.addEventListener('click', function () { switchSession(this.closest('[data-id]').getAttribute('data-id')); }); });
    el.querySelectorAll('[data-del]').forEach(function (btn) { btn.addEventListener('click', function (e) { e.stopPropagation(); deleteSession(this.getAttribute('data-del')); }); });
    el.querySelectorAll('[data-rename]').forEach(function (btn) { btn.addEventListener('click', function (e) { e.stopPropagation(); renameSession(this.getAttribute('data-rename')); }); });
  }

  var renamingId = null;
  function renameSession(id) {
    var item = document.querySelector('.sess-item[data-id="' + id + '"]');
    if (!item) return;
    var label = item.querySelector('.sess-item-p'), cur = label.textContent;
    var inp = document.createElement('input');
    inp.className = 'rename-inp'; inp.type = 'text'; inp.value = cur;
    inp.setAttribute('data-orig', cur);
    label.innerHTML = ''; label.appendChild(inp);
    inp.focus(); inp.select();
    renamingId = id;
    inp.addEventListener('keydown', function (e) {
      if (e.key === 'Enter') { e.preventDefault(); doSaveRename(id, inp.value); }
      if (e.key === 'Escape') { e.preventDefault(); doCancelRename(id); }
    });
    inp.addEventListener('blur', function () { doSaveRename(id, inp.value); });
  }
  function doSaveRename(id, val) {
    if (renamingId !== id) return;
    val = val.trim();
    if (!val) { doCancelRename(id); return; }
    Store.renameSession(id, val);
    renamingId = null;
    renderSessions();
  }
  function doCancelRename(id) {
    if (renamingId !== id) return;
    renamingId = null;
    renderSessions();
  }

  function newChat() {
    Store.setCurId('');
    document.getElementById('ws-body').innerHTML = welcomeHtml();
    document.getElementById('ws-panel').classList.remove('open'); panelsOpen = false;
    renderSessions();
    document.getElementById('ws-inp-field').focus();
  }

  function switchSession(id) {
    Store.setCurId(id);
    var msgs = Store.getConv(id), body = document.getElementById('ws-body');
    body.innerHTML = '';
    if (msgs.length === 0) body.innerHTML = welcomeHtml();
    else {
      for (var i = 0; i < msgs.length; i++) {
        body.appendChild(renderMsg(msgs[i].role, msgs[i].text, msgs[i].ts));
      }
      if (body.lastChild) body.lastChild.scrollIntoView({ block: 'start' });
    }
    document.getElementById('ws-panel').classList.remove('open'); panelsOpen = false;
    renderSessions();
    document.getElementById('ws-inp-field').focus();
  }

  function deleteSession(id) { var cur = Store.getCurId(); Store.removeSession(id); if (cur === id) newChat(); else renderSessions(); }

  function formatTime(ts) {
    if (!ts) return '';
    var diff = (Date.now() - ts) / 1000;
    if (diff < 5) return 'ora';
    if (diff < 60) return Math.round(diff) + 's';
    if (diff < 3600) return Math.round(diff / 60) + 'min';
    if (diff < 86400) return Math.round(diff / 3600) + 'h';
    return new Date(ts).toLocaleDateString('it-IT', { day: 'numeric', month: 'short' });
  }

  function renderMsg(role, text, ts) {
    var div = document.createElement('div');
    div.className = 'm ' + role;
    div.innerHTML = (role === 'bot' ? renderMarkdown(text) : escHtml(text)) + '<div class="m-t">' + formatTime(ts) + '</div>';
    if (role === 'bot') addCopyButtons(div);
    return div;
  }

  function addCopyButtons(el) {
    var blocks = el.querySelectorAll('pre');
    blocks.forEach(function (pre) {
      var btn = document.createElement('button');
      btn.className = 'copy-btn';
      btn.textContent = T('copy');
      pre.style.position = 'relative';
      pre.appendChild(btn);
      btn.addEventListener('click', function () {
        var code = pre.querySelector('code');
        if (!code) return;
        navigator.clipboard.writeText(code.textContent).then(function () {
          btn.textContent = T('copied');
          btn.classList.add('copied');
          setTimeout(function () { btn.textContent = T('copy'); btn.classList.remove('copied'); }, 2000);
        });
      });
    });
  }

  function addMsg(text, role, ts) {
    var body = document.getElementById('ws-body'), div = renderMsg(role, text, ts);
    body.appendChild(div);
    div.scrollIntoView({ behavior: 'smooth', block: 'start' });
    return div;
  }

  function send() {
    var input = document.getElementById('ws-inp-field'), text = input.value.trim();
    if (!text || loading) return;
    input.value = '';
    addMsg(text, 'user', Date.now());
    showTyping(true);
    showError('');
    var sid = Store.getCurId(), retries = 0, msgTs = Date.now();
    if (sid) Store.addMsgToConv(sid, 'user', text, msgTs);

    function attempt() {
      var xhr = new XMLHttpRequest();
      xhr.open('POST', BASE_URL + '/agents/' + AGENT_ID + '/runs', true);
      xhr.setRequestHeader('Content-Type', 'application/x-www-form-urlencoded');
      if (Lang !== 'auto') xhr.setRequestHeader('x-user-language', Lang);

      var acc = '';          // testo dell'assistente accumulato dai delta
      var seen = 0;          // caratteri già letti da xhr.responseText
      var pending = '';      // riga SSE incompleta
      var botDiv = null;     // nodo del messaggio in streaming
      var sessionId = '';
      var finalContent = '';
      var renderTimer = null;

      function bodyEl() { return document.getElementById('ws-body'); }
      function nearBottom() {
        var b = bodyEl();
        return !b || (b.scrollHeight - b.scrollTop - b.clientHeight) < 160;
      }
      function scrollToBottom() {
        var b = bodyEl();
        if (b) b.scrollTop = b.scrollHeight;
      }
      function ensureBot() {
        if (!botDiv) {
          showTyping(false);
          botDiv = document.createElement('div');
          botDiv.className = 'm bot streaming';
          bodyEl().appendChild(botDiv);
          scrollToBottom();
        }
        return botDiv;
      }
      function paint() {
        renderTimer = null;
        if (!botDiv) return;
        var stick = nearBottom();
        botDiv.innerHTML = renderMarkdown(acc, true);
        if (stick) scrollToBottom();
      }
      function schedulePaint() {
        if (renderTimer) return;
        renderTimer = setTimeout(paint, 70);
      }
      function handleLine(raw) {
        var line = raw.trim();
        if (line.indexOf('data: ') !== 0) return;
        var d;
        try { d = JSON.parse(line.slice(6)); } catch (e) { return; }
        var ev = (d.event || '').toLowerCase();
        if (ev === 'runcontent') {
          if (d.content) { acc += d.content; ensureBot(); schedulePaint(); }
        } else if (ev === 'runcompleted') {
          if (d.session_id) sessionId = d.session_id;
          if (d.content) finalContent = d.content;
        } else if (ev === 'toolcallstarted') {
          if (!botDiv) showTyping(true);
        }
      }

      // Risposta in streaming: l'utente legge mentre il modello scrive.
      xhr.onprogress = function () {
        var full = xhr.responseText || '';
        var chunk = full.substring(seen);
        if (!chunk) return;
        seen = full.length;
        pending += chunk;
        var lines = pending.split('\n');
        pending = lines.pop();
        for (var i = 0; i < lines.length; i++) handleLine(lines[i]);
      };

      xhr.onload = function () {
        if (pending) handleLine(pending);

        if (xhr.status === 200) {
          if (renderTimer) { clearTimeout(renderTimer); renderTimer = null; }
          if (finalContent) acc = finalContent;
          showTyping(false);

          if (acc) {
            var ts = Date.now();
            if (botDiv) {
              botDiv.classList.remove('streaming');
              botDiv.innerHTML = renderMarkdown(acc) + '<div class="m-t">' + formatTime(ts) + '</div>';
              addCopyButtons(botDiv);
              scrollToBottom();
              addVoteButtons(botDiv, text, acc, sessionId);
            } else {
              var el = addMsg(acc, 'bot', ts);
              addVoteButtons(el, text, acc, sessionId);
            }
            if (sessionId) {
              Store.setCurId(sessionId);
              Store.addSession(sessionId, text);
              if (sessionId !== sid) Store.addMsgToConv(sessionId, 'user', text, msgTs);
              Store.addMsgToConv(sessionId, 'bot', acc, ts);
              renderSessions();
            }
          } else if (!botDiv) {
            addMsg(T('empty'), 'bot', Date.now());
          }
        } else if (retries < MAX_RETRIES) {
          retries++; setTimeout(attempt, RETRY_DELAY);
        } else {
          showTyping(false);
          showError(T('error'));
        }
      };

      xhr.onerror = function () {
        if (retries < MAX_RETRIES) { retries++; setTimeout(attempt, RETRY_DELAY); }
        else { showTyping(false); showError(T('error')); }
      };

      var params = 'message=' + encodeURIComponent(text);
      if (sid) params += '&session_id=' + encodeURIComponent(sid);
      xhr.send(params);
    }
    attempt();
  }

  function parseSSE(raw) {
    var result = { content: '', session_id: '' };
    var lines = raw.split('\n');
    for (var i = 0; i < lines.length; i++) {
      if (lines[i].startsWith('data: ')) {
        try { var d = JSON.parse(lines[i].slice(6)); if (d.event && d.event.toLowerCase().indexOf('runcompleted') >= 0 || d.event && d.event.toLowerCase().indexOf('complete') >= 0) { if (d.content) result.content = d.content.trim(); if (d.session_id) result.session_id = d.session_id; } } catch (_) {}
      }
    }
    return result;
  }

  function showTyping(show) { loading = show; document.getElementById('ws-typing').style.display = show ? 'flex' : 'none'; document.getElementById('ws-send-btn').disabled = show; }
  function showError(msg) { var el = document.getElementById('ws-err'); el.textContent = msg; el.style.display = msg ? 'block' : 'none'; }

  // ---------------------------------------------------------------------
  // Note di rilascio: cosa è cambiato nelle ultime formazioni
  // ---------------------------------------------------------------------
  var releasesCache = [];

  function releaseDate(ts) {
    try {
      var locale = { it: 'it-IT', en: 'en-GB', fr: 'fr-FR', de: 'de-DE', nl: 'nl-NL' }[Lang] || 'it-IT';
      var d = new Date(ts * 1000);
      var date = d.toLocaleDateString(locale, { day: 'numeric', month: 'long', year: 'numeric' });
      var time = d.toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
      return date + ' · ' + time;
    } catch (e) { return ''; }
  }

  // Spazio Confluence -> lingua/bandierina: cosi' si capisce subito
  // quale guida (e in che lingua) e' stata aggiornata.
  var SPACE_LANG = {
    GOLIT: { flag: '🇮🇹', label: 'Italiano' },
    GOLFR: { flag: '🇫🇷', label: 'Francese' },
    GSE: { flag: '🇬🇧', label: 'Inglese' },
    GOL: { flag: '🇩🇪', label: 'Tedesco' },
    GSN2: { flag: '🇳🇱', label: 'Olandese' },
    GSN: { flag: '🇳🇱', label: 'Olandese' },
    POR: { flag: '🇩🇪', label: 'Portal DE' },
    POREN: { flag: '🇬🇧', label: 'Portal EN' },
    PORFR: { flag: '🇫🇷', label: 'Portal FR' },
    PORIT: { flag: '🇮🇹', label: 'Portal IT' },
    PORNL: { flag: '🇳🇱', label: 'Portal NL' },
    NA: { flag: '🧩', label: 'Nexxchange App' },
    PDF: { flag: '📄', label: 'PDF' },
    WEB: { flag: '🌐', label: 'Sito web' }
  };

  function releaseItems(rel) {
    var items = [];
    (rel.added || []).forEach(function (x) { items.push({ kind: 'added', title: x.title, space: x.space, url: x.url }); });
    (rel.updated || []).forEach(function (x) { items.push({ kind: 'updated', title: x.title, space: x.space, url: x.url }); });
    (rel.removed || []).forEach(function (x) { items.push({ kind: 'removed', title: x.title, space: x.space, url: x.url }); });
    if (rel.website) items.push({ kind: 'updated', title: 'nexxchange.com', space: 'WEB', url: 'https://www.nexxchange.com' });
    return items;
  }

  function newsBadgeCount() {
    var seen = Number(localStorage.getItem('ws_seen_release') || 0);
    var count = 0;
    for (var i = 0; i < releasesCache.length; i++) {
      if (Number(releasesCache[i].ts) > seen) count++;
      else break;
    }
    return count;
  }

  function updateNewsBadge() {
    var badge = document.getElementById('ws-news-badge');
    if (!badge) return;
    var n = newsBadgeCount();
    badge.textContent = n > 0 ? String(n) : '';
    badge.style.display = n > 0 ? 'flex' : 'none';
  }

  function renderNews() {
    ensureNewsOverlay();
    var body = document.getElementById('ws-news-body');
    var title = document.querySelector('#ws-news .ws-news-title');
    if (title) title.textContent = T('news');
    if (!body) return;

    if (!releasesCache.length) {
      body.innerHTML = '<div class="ws-news-empty">' + T('newsEmpty') + '</div>';
      return;
    }

    var html = '';
    var shown = 0;
    releasesCache.slice(0, 3).forEach(function (rel) {
      var items = releaseItems(rel);
      if (!items.length) return;
      var isLatest = shown === 0;
      shown++;
      html += '<div class="ws-rel' + (isLatest ? ' open latest' : '') + '">';
      html += '<button type="button" class="ws-rel-head">';
      html += '<span class="ws-rel-dot"></span>';
      html += '<span class="ws-rel-main">';
      html += '<span class="ws-rel-date">' + releaseDate(rel.ts) + '</span>';
      if (isLatest) html += '<span class="ws-rel-latest">' + T('newsLatest') + '</span>';
      html += '<span class="ws-rel-iso">' + (rel.date || '') + '</span>';
      html += '</span>';
      html += '<span class="ws-rel-count">' + items.length + '</span>';
      html += '<span class="ws-rel-chev">\u203a</span>';
      html += '</button>';
      html += '<ul class="ws-rel-list">';
      items.forEach(function (it) {
        var label = it.kind === 'added' ? T('newsAdded') : (it.kind === 'removed' ? T('newsRemoved') : T('newsUpdated'));
        var link = it.url
          ? '<a href="' + it.url + '" target="_blank" rel="noopener">' + escHtml(it.title) + '</a>'
          : escHtml(it.title);
        var lang = SPACE_LANG[(it.space || '').toUpperCase()] || { flag: '', label: it.space || '' };
        html += '<li class="ws-rel-item">';
        html += '<span class="ws-rel-kind ' + it.kind + '">' + label + '</span>';
        html += '<span class="ws-rel-space" title="' + escHtml(lang.label) + '">' +
                (lang.flag ? lang.flag + ' ' : '') + escHtml(it.space || '') + '</span>';
        html += '<span class="ws-rel-title">' + link + '</span>';
        html += '</li>';
      });
      html += '</ul></div>';
    });

    body.innerHTML = html || '<div class="ws-news-empty">' + T('newsEmpty') + '</div>';

    Array.prototype.forEach.call(body.querySelectorAll('.ws-rel-head'), function (btn) {
      btn.addEventListener('click', function () {
        btn.parentElement.classList.toggle('open');
      });
    });
  }

  function ensureNewsOverlay() {
    if (document.getElementById('ws-news')) return;
    var el = document.createElement('div');
    el.id = 'ws-news';
    el.innerHTML =
      '<div class="ws-news-card">' +
      '<div class="ws-news-head"><span class="ws-news-title">' + T('news') + '</span>' +
      '<button id="ws-news-close" aria-label="Chiudi">&times;</button></div>' +
      '<div class="ws-news-body" id="ws-news-body"></div>' +
      '</div>';
    document.body.appendChild(el);
    el.addEventListener('click', function (e) { if (e.target === el) closeNews(); });
    document.getElementById('ws-news-close').addEventListener('click', closeNews);
  }

  function openNews() {
    renderNews();
    document.getElementById('ws-news').classList.add('open');
    var latest = releasesCache.length ? Number(releasesCache[0].ts) : 0;
    if (latest) safeSet('ws_seen_release', String(latest));
    updateNewsBadge();
  }

  function closeNews() {
    var el = document.getElementById('ws-news');
    if (el) el.classList.remove('open');
  }

  function refreshNews(announce) {
    var xhr = new XMLHttpRequest();
    xhr.open('GET', BASE_URL + '/api/releases?limit=10', true);
    xhr.onload = function () {
      if (xhr.status !== 200) return;
      try {
        var data = JSON.parse(xhr.responseText) || {};
        releasesCache = data.releases || [];
      } catch (e) { return; }

      updateNewsBadge();
      if (document.getElementById('ws-news')) renderNews();
      else if (announce) {
        // avviso con i titoli di cosa è cambiato
        if (releasesCache.length) {
          var names = releaseItems(releasesCache[0]).map(function (i) { return i.title; });
          var shown = names.slice(0, 2).join(', ');
          var extra = names.length > 2 ? ' +' + (names.length - 2) : '';
          showToast('📚 ' + shown + extra, openNews);
          var latest = Number(releasesCache[0].ts);
          if (latest) safeSet('ws_seen_release', String(latest));
          updateNewsBadge();
        }
      }
    };
    xhr.send();
  }


  // ---------------------------------------------------------------------
  // Aggiornamento automatico: se viene pubblicata una nuova versione, la
  // pagina si ricarica da sola (la conversazione è salvata, non si perde).
  // ---------------------------------------------------------------------
  var loadedVersion = '';
  var versionChecked = false;

  function currentAssetVersion() {
    var tag = document.querySelector('script[src*="/static/widget.js"]');
    if (!tag) return '';
    var match = /[?&]v=([a-z0-9]+)/i.exec(tag.getAttribute('src') || '');
    return match ? match[1] : '';
  }

  function showUpdateBanner(version) {
    if (document.getElementById('ws-update')) return;
    var el = document.createElement('button');
    el.id = 'ws-update';
    el.type = 'button';
    el.textContent = '⬆️ ' + T('update') + ' · ' + version;
    el.addEventListener('click', function () { location.reload(); });
    document.body.appendChild(el);
  }

  function checkVersion() {
    fetch(BASE_URL + '/api/version', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) {
        if (!d || !d.version) return;
        if (!loadedVersion) {
          loadedVersion = currentAssetVersion() || d.version;
          versionChecked = true;
          return;
        }
        if (d.version !== loadedVersion) {
          // niente messaggi in volo e campo vuoto: ricarico in automatico
          var inp = document.getElementById('ws-inp-field');
          if (!loading && (!inp || !inp.value.trim())) {
            location.reload();
            return;
          }
          showUpdateBanner(d.version);
        }
      })
      .catch(function () {});
  }

  function watchVersion() {
    loadedVersion = currentAssetVersion();
    checkVersion();
    setInterval(checkVersion, 90000);

    // Quando l'utente riapre l'app (o torna sulla scheda) controlliamo subito:
    // chi ha una versione vecchia si aggiorna senza dover ricaricare a mano.
    var lastCheck = 0;
    function checkNow() {
      if (Date.now() - lastCheck < 15000) return;
      lastCheck = Date.now();
      checkVersion();
    }
    document.addEventListener('visibilitychange', function () {
      if (document.visibilityState === 'visible') checkNow();
    });
    window.addEventListener('focus', checkNow);
    window.addEventListener('online', checkNow);
    window.addEventListener('pageshow', checkNow);
  }

  // Feedback 👍/👎 (solo raccolta: non modifica da sola la knowledge base)
  function addVoteButtons(el, question, answer, sessionId) {
    if (!el || el.querySelector('.ws-vote')) return;
    var row = document.createElement('div');
    row.className = 'ws-vote';
    var done = false;

    function post(rating, comment, who) {
      try {
        fetch(BASE_URL + '/api/feedback', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            rating: rating,
            session_id: sessionId || '',
            language: uiLang(),
            question: question || '',
            answer: answer || '',
            comment: comment || '',
            reporter: (who && who.name) || '',
            club: (who && who.club) || ''
          })
        }).catch(function () {});
      } catch (e) {}
    }

    function finish(rating, comment, who) {
      if (done) return;
      done = true;
      if (who && (who.name || who.club)) {
        safeSet('ws_author', JSON.stringify({ name: who.name || '', club: who.club || '' }));
      }
      post(rating, comment, who);
      row.innerHTML = '';
      row.classList.add('done');
      var thanks = document.createElement('span');
      thanks.className = 'ws-vote-thanks';
      thanks.textContent = T('voteThanks');
      row.appendChild(thanks);
    }

    function buildButtons() {
      row.innerHTML = '';
      row.classList.remove('done');

      var up = document.createElement('button');
      up.type = 'button';
      up.className = 'ws-vote-btn';
      up.textContent = '👍';
      up.title = 'Utile';
      up.addEventListener('click', function (e) { e.stopPropagation(); finish('up', ''); });

      var down = document.createElement('button');
      down.type = 'button';
      down.className = 'ws-vote-btn';
      down.textContent = '👎';
      down.title = 'Non utile';
      // NON invia subito: apre il campo per spiegare
      down.addEventListener('click', function (e) { e.stopPropagation(); askComment(); });

      row.appendChild(up);
      row.appendChild(down);
    }

    function askComment() {
      row.innerHTML = '';
      var box = document.createElement('div');
      box.className = 'ws-vote-comment';

      var input = document.createElement('input');
      input.type = 'text';
      input.placeholder = T('commentAsk');
      input.maxLength = 500;

      // Chi lascia il commento? Facoltativo, ma comodo per l'admin.
      var saved = {};
      try { saved = JSON.parse(localStorage.getItem('ws_author')) || {}; } catch (e) { saved = {}; }

      var meta = document.createElement('div');
      meta.className = 'ws-vote-meta';

      var nameInput = document.createElement('input');
      nameInput.type = 'text';
      nameInput.placeholder = T('nameAsk');
      nameInput.maxLength = 60;
      nameInput.value = saved.name || '';
      nameInput.autocomplete = 'name';

      var clubInput = document.createElement('input');
      clubInput.type = 'text';
      clubInput.placeholder = T('clubAsk');
      clubInput.maxLength = 60;
      clubInput.value = saved.club || '';
      clubInput.autocomplete = 'organization';

      meta.appendChild(nameInput);
      meta.appendChild(clubInput);

      function who() {
        return { name: nameInput.value.trim(), club: clubInput.value.trim() };
      }

      var send = document.createElement('button');
      send.type = 'button';
      send.className = 'ws-vote-send';
      send.textContent = T('commentSend');
      send.addEventListener('click', function (e) {
        e.stopPropagation();
        finish('down', input.value.trim(), who());
      });

      var cancel = document.createElement('button');
      cancel.type = 'button';
      cancel.className = 'ws-vote-skip';
      cancel.textContent = T('commentCancel');
      // annulla: nessun voto registrato, torna ai pollici
      cancel.addEventListener('click', function (e) {
        e.stopPropagation();
        buildButtons();
      });

      [input, nameInput, clubInput].forEach(function (field) {
        field.addEventListener('keydown', function (e) {
          e.stopPropagation();
          if (e.key === 'Enter') { e.preventDefault(); finish('down', input.value.trim(), who()); }
          if (e.key === 'Escape') { buildButtons(); }
        });
      });

      box.appendChild(input);
      box.appendChild(meta);
      box.appendChild(send);
      box.appendChild(cancel);
      row.appendChild(box);
      setTimeout(function () { try { input.focus(); } catch (e) {} }, 50);
    }

    buildButtons();
    el.appendChild(row);
  }

  function showToast(text, onClick) {
    var el = document.getElementById('ws-toast');
    if (!el) {
      el = document.createElement('div');
      el.id = 'ws-toast';
      document.body.appendChild(el);
    }
    el.textContent = text;
    el.onclick = onClick || null;
    el.style.cursor = onClick ? 'pointer' : 'default';
    el.classList.add('show');
    clearTimeout(el._t);
    el._t = setTimeout(function () { el.classList.remove('show'); }, 8000);
  }

  // Ogni minuto chiede se è appena finita una formazione: se sì, avvisa.
  // Non serve ricaricare: la knowledge base è già aggiornata.
  var kbSeen = null;
  function watchKnowledgeBase() {
    function check() {
      var xhr = new XMLHttpRequest();
      xhr.open('GET', BASE_URL + '/hooks/status', true);
      xhr.onload = function () {
        if (xhr.status !== 200) return;
        try {
          var s = JSON.parse(xhr.responseText) || {};
          var done = Number(s.last_ingest_done || 0);
          if (kbSeen === null) { kbSeen = done; return; }
          if (done > kbSeen) {
            kbSeen = done;
            refreshNews(true);
          }
        } catch (e) {}
      };
      xhr.send();
    }
    check();
    refreshNews(false);
    setInterval(check, 60000);
  }

  function escHtml(t) { return t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }

  function renderMarkdown(text, streaming) {
    var html = escHtml(text)
      // il modello a volte scrive //wiki-images/... : in HTML sarebbe un URL
      // protocol-relative e l'immagine non si vedrebbe
      .replace(/\]\(\/\//g, '](/');

    // Mentre la risposta scorre il markdown viene ridisegnato molte volte:
    // se ci fossero <img> verrebbero ricreate (e ricaricate) a ogni chunk,
    // con l'effetto "sfarfallio". Le immagini si mostrano solo alla fine.
    if (streaming) {
      html = html.replace(/!\[[^\]]*\]\([^)]*\)?/g, '').replace(/!\[[^\]]*$/g, '');
    }

    html = html
      .replace(/```(\w*)\n?([\s\S]*?)```/g, '<pre><code>$2</code></pre>')
      .replace(/`([^`]+)`/g, '<code>$1</code>')
      .replace(/!\[([^\]]*)\]\(([^)]+)\)/g, '<img src="$2" alt="$1" loading="lazy" decoding="async" onerror="this.style.display=\'none\'">')
      .replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
      .replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
      .replace(/\*([^*]+)\*/g, '<em>$1</em>');
    if (html.includes('\n\n')) { var parts = html.split('\n\n'); html = parts.map(function (p) { return '<p>' + p.replace(/\n/g, '<br>') + '</p>'; }).join(''); }
    else { html = '<p>' + html.replace(/\n/g, '<br>') + '</p>'; }
    return html;
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
