/* Latin Beyond — private revision app.
 * Book content lives in data/*.enc (AES-GCM, key from your passphrase), so the public repo
 * holds no readable book text. Progress lives in localStorage and syncs through a private gist.
 */
(function () {
  'use strict';
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => Array.from(el.querySelectorAll(s));
  const app = $('#app');
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const LS = {
    get(k, d) { try { const v = localStorage.getItem('lb.' + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem('lb.' + k, JSON.stringify(v)); } catch (e) { } },
    del(k) { try { localStorage.removeItem('lb.' + k); } catch (e) { } }
  };
  const DAY = 864e5;
  const short = (t, n = 42) => { t = String(t || ''); return t.length > n ? t.slice(0, n - 1).replace(/\s+\S*$/, '') + '…' : t; };
  const BOXDAYS = [0, 1, 3, 7, 16, 35, 90];
  const MODE_HINT = {
    la: 'Answer in Latin. Word order is not marked.',
    en: 'Answer in English. Slash alternatives in the key all count.',
    short: 'Short answer. Abbreviations such as nom, acc, sg, pl are fine.',
    self: 'Check your answer against the key.',
    'passage-en': 'Translate the passage. The marking compares it with the model translation; you make the final call.',
    'passage-la': 'Translate into Latin. The marking compares it with the model version; you make the final call.',
    open: 'No answer key in the book for this one. Write it, then mark yourself (or ask Claude).'
  };

  // ---------------------------------------------------------------- state
  const S = {
    meta: null, key: null, index: null, books: {}, settings: LS.get('settings', {}),
    prog: LS.get('prog', null) || { items: {}, vocab: {}, seen: {}, drafts: {}, last: null, v: 1 }
  };
  const settings = (k, d) => (S.settings[k] ?? d);
  function saveSettings() { LS.set('settings', S.settings); }
  function saveProg(push = true) { LS.set('prog', S.prog); updateBadge(); if (push) Sync.schedule(); }
  document.documentElement.style.setProperty('--fs', (settings('fs', 17)) + 'px');

  function toast(msg, ms = 2200) {
    const t = $('#toast'); t.textContent = msg; t.classList.add('show');
    clearTimeout(toast._t); toast._t = setTimeout(() => t.classList.remove('show'), ms);
  }

  // ---------------------------------------------------------------- crypto
  const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  async function deriveKey(pw, meta) {
    const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(pw), 'PBKDF2', false, ['deriveKey']);
    return crypto.subtle.deriveKey({ name: 'PBKDF2', salt: b64(meta.salt), iterations: meta.iter, hash: 'SHA-256' },
      base, { name: 'AES-GCM', length: 256 }, false, ['decrypt']);
  }
  async function unseal(str) {
    const buf = b64(str.trim());
    const raw = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: buf.slice(0, 12) }, S.key, buf.slice(12));
    const ds = new Blob([raw]).stream().pipeThrough(new DecompressionStream('gzip'));
    return JSON.parse(await new Response(ds).text());
  }
  async function fetchText(url) {
    const r = await fetch(url + (url.includes('?') ? '&' : '?') + 'v=' + (S.meta ? S.meta.version : Date.now()));
    if (!r.ok) throw new Error('Could not load ' + url);
    return r.text();
  }
  async function unlock(pw) {
    S.meta = JSON.parse(await fetchText('data/meta.json'));
    S.key = await deriveKey(pw, S.meta);
    const ok = await unseal(S.meta.check).then(x => x && x.ok).catch(() => false);
    if (!ok) { S.key = null; return false; }
    S.index = await unseal(await fetchText('data/index.enc'));
    return true;
  }
  async function book(id) {
    if (S.books[id]) return S.books[id];
    const meta = S.index.books.find(b => b.id === id);
    if (!meta) throw new Error('No such book');
    const bk = await unseal(await fetchText('data/' + meta.file));
    // indexes for quick lookups
    bk._ex = {}; bk._chap = {};
    for (const c of bk.chapters) {
      bk._chap[c.id] = c;
      c.sections.forEach((s, si) => s.blocks.forEach(b => { if (b.type === 'ex') { b._c = c.id; b._s = si; bk._ex[b.id] = b; } }));
    }
    S.books[id] = bk;
    return bk;
  }

  // ---------------------------------------------------------------- progress helpers
  const itemKey = (ex, it) => it ? ex.id + '#' + it.n : ex.id;
  function exItems(ex) { return ex.items && ex.items.length ? ex.items : [{ n: 0, q: '', a: ex.a, passage: true }]; }
  function exKey(ex, it) { return it && it.n ? itemKey(ex, it) : ex.id; }
  function record(id, verdict, answer, extra) {
    const now = Date.now();
    const r = S.prog.items[id] || { box: 0, n: 0 };
    const first = !r.s;
    r.n = (r.n || 0) + 1; r.s = verdict; r.a = answer; r.t = now;
    if (verdict === 'r') r.box = first ? 3 : Math.min((r.box || 0) + 1, BOXDAYS.length - 1);
    else if (verdict === 'c') r.box = Math.min(r.box || 0, 1);
    else r.box = 0;
    r.due = now + BOXDAYS[r.box] * DAY;
    if (extra) Object.assign(r, extra);
    S.prog.items[id] = r; saveProg();
    return r;
  }
  function exStats(ex) {
    let r = 0, c = 0, w = 0; const its = exItems(ex);
    for (const it of its) { const p = S.prog.items[exKey(ex, it)]; if (!p || !p.s) continue; p.s === 'r' ? r++ : p.s === 'c' ? c++ : w++; }
    return { r, c, w, total: its.length, done: r + c + w };
  }
  function prefixStats(prefix, total) {
    let r = 0, c = 0, w = 0;
    for (const k in S.prog.items) {
      if (!k.startsWith(prefix)) continue;
      const s = S.prog.items[k].s; if (s === 'r') r++; else if (s === 'c') c++; else if (s === 'w') w++;
    }
    return { r, c, w, total, done: r + c + w };
  }
  function bar(st) {
    const t = Math.max(st.total, 1);
    return `<div class="bar"><i class="r" style="width:${100 * st.r / t}%"></i><i class="c" style="width:${100 * st.c / t}%"></i><i class="w" style="width:${100 * st.w / t}%"></i></div>`;
  }
  function dueItems() {
    const now = Date.now(); const out = [];
    for (const k in S.prog.items) { const p = S.prog.items[k]; if (p.s && p.s !== 'r' && (p.due || 0) <= now) out.push(k); }
    for (const k in S.prog.items) { const p = S.prog.items[k]; if (p.s === 'r' && p.box < 3 && (p.due || 0) <= now) out.push(k); }
    return out;
  }
  function dueVocab() {
    const now = Date.now(); let n = 0;
    for (const k in S.prog.vocab) { const v = S.prog.vocab[k]; if ((v.due || 0) <= now && v.box < 5) n++; }
    return n;
  }
  function updateBadge() { const n = S.index ? dueItems().length : 0; $('#dueBadge').textContent = n ? String(n) : ''; }
  function bookOfKey(k) { const id = k.split('-')[0]; return S.index.books.find(b => k.startsWith(b.id + '-')) ? id : null; }

  // ---------------------------------------------------------------- sync (private gist)
  const GIST_FILE = 'latinbeyond-progress.json';
  const Sync = {
    timer: null, busy: false, lastOk: LS.get('lastSync', 0),
    on() { return !!settings('ghToken'); },
    dot(state) { const d = $('#syncDot'); d.className = state || (this.on() ? 'ok' : ''); d.title = this.on() ? ('Synced ' + (this.lastOk ? new Date(this.lastOk).toLocaleString() : 'never')) : 'Sync not set up'; },
    headers() { return { Authorization: 'Bearer ' + settings('ghToken'), Accept: 'application/vnd.github+json' }; },
    async findGist() {
      if (settings('gistId')) return settings('gistId');
      for (let page = 1; page < 6; page++) {
        const r = await fetch('https://api.github.com/gists?per_page=100&page=' + page, { headers: this.headers() });
        if (!r.ok) throw new Error('GitHub said ' + r.status);
        const list = await r.json();
        const g = list.find(g => g.files && g.files[GIST_FILE]);
        if (g) { S.settings.gistId = g.id; saveSettings(); return g.id; }
        if (list.length < 100) break;
      }
      const r = await fetch('https://api.github.com/gists', {
        method: 'POST', headers: this.headers(),
        body: JSON.stringify({ description: 'Latin Beyond progress (private)', public: false, files: { [GIST_FILE]: { content: JSON.stringify(S.prog) } } })
      });
      if (!r.ok) throw new Error('Could not create gist (' + r.status + ')');
      const g = await r.json(); S.settings.gistId = g.id; saveSettings(); return g.id;
    },
    merge(remote) {
      if (!remote || typeof remote !== 'object') return false;
      let changed = false;
      for (const part of ['items', 'vocab', 'seen', 'drafts']) {
        const L = S.prog[part] = S.prog[part] || {}; const R = remote[part] || {};
        for (const k in R) {
          const rt = typeof R[k] === 'number' ? R[k] : (R[k] && R[k].t) || 0;
          const lt = typeof L[k] === 'number' ? L[k] : (L[k] && L[k].t) || 0;
          if (rt > lt) { L[k] = R[k]; changed = true; }
        }
      }
      if (remote.last && (!S.prog.last || remote.last.t > S.prog.last.t)) { S.prog.last = remote.last; changed = true; }
      return changed;
    },
    async pull() {
      if (!this.on() || this.busy) return;
      this.busy = true; this.dot('busy');
      try {
        const id = await this.findGist();
        const r = await fetch('https://api.github.com/gists/' + id, { headers: this.headers(), cache: 'no-store' });
        if (r.status === 404) { S.settings.gistId = null; saveSettings(); throw new Error('Gist missing'); }
        if (!r.ok) throw new Error('GitHub said ' + r.status);
        const g = await r.json(); const f = g.files[GIST_FILE];
        let txt = f.content;
        if (f.truncated) txt = await (await fetch(f.raw_url)).text();
        const changed = this.merge(JSON.parse(txt || '{}'));
        if (changed) { saveProg(false); this.onChange && this.onChange(); }
        this.lastOk = Date.now(); LS.set('lastSync', this.lastOk); this.dot('ok');
        this.busy = false;
        if (this.dirty) this.push();
      } catch (e) { this.busy = false; this.dot('err'); console.warn(e); }
    },
    schedule() { if (!this.on()) return; this.dirty = true; clearTimeout(this.timer); this.timer = setTimeout(() => this.push(), 3500); },
    async push(keepalive) {
      if (!this.on()) return;
      if (this.busy && !keepalive) { this.schedule(); return; }
      this.busy = true; this.dot('busy');
      try {
        const id = await this.findGist();
        const r = await fetch('https://api.github.com/gists/' + id, {
          method: 'PATCH', headers: this.headers(), keepalive: !!keepalive,
          body: JSON.stringify({ files: { [GIST_FILE]: { content: JSON.stringify(S.prog) } } })
        });
        if (!r.ok) throw new Error('GitHub said ' + r.status);
        this.dirty = false; this.lastOk = Date.now(); LS.set('lastSync', this.lastOk); this.dot('ok');
      } catch (e) { this.dot('err'); console.warn(e); }
      this.busy = false;
    }
  };
  document.addEventListener('visibilitychange', () => {
    if (!S.key) return;
    if (document.visibilityState === 'hidden' && Sync.dirty) Sync.push(true);
    if (document.visibilityState === 'visible') Sync.pull();
  });

  // ---------------------------------------------------------------- AI marking (optional)
  async function askClaude(ex, it, answer) {
    const key = settings('aiKey'); if (!key) throw new Error('Add an Anthropic API key in Settings first.');
    const q = (it && it.q ? it.q : '').replace(/<[^>]+>/g, '');
    const passage = (ex.passage || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').slice(0, 6000);
    const model = (it && it.a) || ex.a || ex.keytext || '(no model answer in the book)';
    const body = {
      model: settings('aiModel', 'claude-haiku-5-5'), max_tokens: 500,
      system: 'You mark a returning Latin learner\'s answers to exercises from a published textbook. Compare the learner\'s answer with the book\'s model answer. Accept any accurate translation, including different but correct English or Latin word order, synonyms and tense renderings the Latin allows. Point out each real error (wrong case, tense, number, person, voice, construction, vocabulary) in one short line each. Reply as JSON only: {"verdict":"right"|"close"|"wrong","feedback":"..."}. Keep feedback under 80 words, British spelling.',
      messages: [{ role: 'user', content: `Exercise instruction: ${ex.instr || ''}\n${passage ? 'Passage: ' + passage + '\n' : ''}${q ? 'Question: ' + q + '\n' : ''}Book's model answer: ${model}\nLearner's answer: ${answer}` }]
    };
    const r = await fetch('https://api.anthropic.com/v1/messages', {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-api-key': key, 'anthropic-version': '2023-06-01', 'anthropic-dangerous-direct-browser-access': 'true' },
      body: JSON.stringify(body)
    });
    if (!r.ok) throw new Error('Claude API error ' + r.status);
    const j = await r.json();
    const txt = (j.content || []).map(c => c.text || '').join('');
    const m = txt.match(/\{[\s\S]*\}/);
    const o = m ? JSON.parse(m[0]) : { verdict: 'close', feedback: txt };
    return { verdict: o.verdict === 'right' ? 'r' : o.verdict === 'wrong' ? 'w' : 'c', feedback: o.feedback || '' };
  }

  // ---------------------------------------------------------------- router
  const routes = [];
  const route = (re, fn) => routes.push([re, fn]);
  async function render() {
    const h = location.hash.slice(1) || '/';
    $('#backBtn').hidden = h === '/' || h === '';
    $$('#tabs a').forEach(a => a.classList.toggle('on', ('#' + h).startsWith(a.getAttribute('href')) && (a.getAttribute('href') !== '#/' || h === '/')));
    if (!S.key) return renderLock();
    for (const [re, fn] of routes) {
      const m = h.match(re);
      if (m) {
        try { await fn(...m.slice(1).map(x => x == null ? undefined : decodeURIComponent(x))); }
        catch (e) { console.error(e); app.innerHTML = `<div class="card"><p>Something went wrong: ${esc(e.message)}</p><p><a href="#/">Home</a></p></div>`; }
        return;
      }
    }
    location.hash = '#/';
  }
  window.addEventListener('hashchange', () => { render().then(() => { if (!render.keepScroll) window.scrollTo(0, 0); render.keepScroll = false; }); });
  $('#backBtn').addEventListener('click', () => history.length > 1 ? history.back() : (location.hash = '#/'));
  function remember(label) { S.prog.last = { h: location.hash, label, t: Date.now() }; saveProg(); }

  // ---------------------------------------------------------------- lock screen
  function renderLock(err) {
    app.innerHTML = `<div class="lock">
      <h1>Latin <em>Beyond</em></h1>
      <p class="muted">Enter your passphrase to open the books on this device.</p>
      <form id="lockf"><input id="pw" type="password" autocomplete="current-password" placeholder="Passphrase" autofocus>
      <button class="btn" style="width:100%">Open</button></form>
      <p class="small" style="color:var(--bad)">${err ? esc(err) : ''}</p></div>`;
    $('#lockf').addEventListener('submit', async e => {
      e.preventDefault();
      const pw = $('#pw').value.trim(); if (!pw) return;
      $('#lockf button').disabled = true; $('#lockf button').textContent = 'Opening…';
      try {
        if (await unlock(pw)) { LS.set('pw', pw); afterUnlock(); }
        else renderLock('That passphrase did not open the books.');
      } catch (e2) { renderLock(e2.message); }
    });
  }
  async function afterUnlock() {
    updateBadge(); Sync.dot(); render();
    Sync.onChange = () => { updateBadge(); if (/^#\/?$/.test(location.hash) || location.hash === '') render(); };
    Sync.pull();
  }

  // ---------------------------------------------------------------- home
  route(/^\/?$/, async () => {
    const books = S.index.books;
    const due = dueItems().length, dv = dueVocab();
    let answered = 0, right = 0;
    for (const k in S.prog.items) { const s = S.prog.items[k].s; if (s) { answered++; if (s === 'r') right++; } }
    const last = S.prog.last;
    app.innerHTML = `
      <h1>Salve, Jonny</h1>
      <p class="muted">${books.length} books, ${books.reduce((a, b) => a + b.questions, 0).toLocaleString()} questions with the books' answers.</p>
      <div class="kpis">
        <div class="kpi"><b>${answered.toLocaleString()}</b><span>answered</span></div>
        <div class="kpi"><b>${answered ? Math.round(100 * right / answered) : 0}%</b><span>right</span></div>
        <div class="kpi"><b>${due + dv}</b><span>due for review</span></div>
      </div>
      <div class="btns" style="margin:1rem 0">
        ${last ? `<a class="btn" href="${esc(last.h)}">Continue: ${esc(last.label || 'where you left off')}</a>` : ''}
        ${due ? `<a class="btn ghost" href="#/review">Review ${due} question${due > 1 ? 's' : ''}</a>` : ''}
        ${dv ? `<a class="btn ghost" href="#/vocab/all/due">${dv} words due</a>` : ''}
      </div>
      <h2>Books</h2>
      <div class="grid">${books.map(b => {
        const st = prefixStats(b.id + '-', b.questions);
        return `<a class="tile" href="#/b/${b.id}"><div class="lvl">${esc(b.level)}</div><h3>${esc(b.title)}</h3><p>${esc(b.blurb)}</p>
          ${bar(st)}<div class="stat">${st.done} / ${b.questions} answered${b.vocab ? ' · ' + b.vocab + ' words' : ''}</div></a>`;
      }).join('')}</div>`;
  });

  // ---------------------------------------------------------------- book
  route(/^\/b\/([^/]+)$/, async (bid) => {
    const meta = S.index.books.find(b => b.id === bid);
    app.innerHTML = `<p class="muted center pad">Opening ${esc(meta ? meta.title : '')}…</p>`;
    const bk = await book(bid);
    app.innerHTML = `
      <div class="crumbs"><a href="#/">Home</a></div>
      <h1>${esc(bk.title)}</h1><p class="muted">${esc(bk.blurb || '')}</p>
      <div class="seg"><a class="on" href="#/b/${bid}">Chapters</a><a href="#/drill/${bid}">Mixed practice</a><a href="#/cards/${bid}">Revision boxes</a><a href="#/vocab/${bid}/all">Vocab</a></div>
      <ul class="list">${bk.chapters.map(c => {
        const m = meta.chapters.find(x => x.id === c.id) || { n: 0, v: 0 };
        const st = prefixStats(c.id + '-', m.n);
        const exN = c.sections.reduce((a, s) => a + s.blocks.filter(b => b.type === 'ex').length, 0);
        const exCount = Object.values(bk._ex).filter(e => e._c === c.id);
        const st2 = { r: 0, c: 0, w: 0, total: m.n }; exCount.forEach(e => { const x = exStats(e); st2.r += x.r; st2.c += x.c; st2.w += x.w; });
        return `<li><a href="#/c/${bid}/${c.id}"><span class="grow"><b>${esc(c.title)}</b>${c.sub ? ` <span class="muted small">· ${esc(c.sub)}</span>` : ''}
          <div class="muted small">${c.ref ? (c.vocab.length ? c.vocab.length + ' words' : c.sections.length + ' pages') : exN + ' exercises · ' + c.sections.length + ' topics'}</div>${m.n ? bar(st2) : ''}</span>
          <span class="meta">${m.n ? (st2.r + st2.c + st2.w) + '/' + m.n : ''}</span></a></li>`;
      }).join('')}</ul>`;
  });

  // ---------------------------------------------------------------- chapter
  route(/^\/c\/([^/]+)\/([^/?]+)(?:\?t=(\w+))?$/, async (bid, cid, tab) => {
    const bk = await book(bid); const c = bk._chap[cid];
    if (!c) throw new Error('Chapter not found');
    tab = tab || (c.ref && !c.sections.length ? 'vocab' : 'learn');
    const tabs = [['learn', 'Topics'], ['ex', 'Exercises'], ['quick', 'Quick look'], ['vocab', 'Vocab']]
      .filter(([t]) => !(t === 'vocab' && !c.vocab.length) && !(t === 'ex' && c.ref) && !(t === 'learn' && !c.sections.length) && !(t === 'quick' && !c.sections.length));
    let body = '';
    if (tab === 'learn') {
      body = `<ul class="list">${c.sections.map((s, i) => {
        const exs = s.blocks.filter(b => b.type === 'ex');
        const st = { r: 0, c: 0, w: 0, total: 0 }; exs.forEach(e => { const x = exStats(e); st.r += x.r; st.c += x.c; st.w += x.w; st.total += x.total; });
        const seen = S.prog.seen[s.id];
        return `<li><a href="#/s/${bid}/${cid}/${i}"><span class="grow">${esc(s.title)}${exs.length ? bar(st) : ''}</span>
          <span class="meta">${exs.length ? exs.length + ' ex' : ''} ${seen ? '✓' : ''}</span></a></li>`;
      }).join('')}</ul>`;
    } else if (tab === 'ex') {
      const exs = c.sections.flatMap(s => s.blocks.filter(b => b.type === 'ex').map(b => [s, b]));
      const hasItems = exs.some(([s, e]) => e.items && e.items.length);
      body = (hasItems ? `<div class="btns" style="margin-bottom:.6rem"><a class="btn small" href="#/drill/${bid}/${cid}">Mixed practice from this chapter</a></div>` : '') + `<ul class="list">${exs.map(([s, e]) => {
        const st = exStats(e);
        const pill = st.done ? `<span class="pill ${st.w ? 'w' : st.c ? 'c' : 'r'}">${st.r}/${st.total}</span>` : `<span class="pill">${st.total}</span>`;
        return `<li><a href="#/e/${bid}/${encodeURIComponent(e.id)}"><span class="grow"><b>${esc(e.label)}</b> <span class="muted small">${esc(s.title)}</span>
          <div class="small muted">${esc(e.sub || e.instr || '')}</div></span>${pill}</a></li>`;
      }).join('')}</ul>`;
    } else if (tab === 'quick') {
      body = quickLook(c);
    } else if (tab === 'vocab') {
      body = vocabIntro(bid, c);
    }
    app.innerHTML = `
      <div class="crumbs"><a href="#/">Home</a> › <a href="#/b/${bid}">${esc(bk.short || bk.title)}</a></div>
      <h1>${esc(c.title)}</h1>
      <div class="seg">${tabs.map(([t, l]) => `<a class="${t === tab ? 'on' : ''}" href="#/c/${bid}/${cid}?t=${t}">${l}</a>`).join('')}</div>
      ${body}`;
    wrapTables(app);
    remember(`${bk.short || bk.title} · ${c.title}`);
  });

  function quickLook(c) {
    return c.sections.map((s, i) => {
      const html = s.blocks.filter(b => b.type === 'notes' || b.type === 'box').map(b => `<div class="${b.type === 'box' ? 'box' : 'notes'}">${b.html}</div>`).join('');
      if (!html) return '';
      return `<details class="acc"><summary><span>${esc(s.title)}</span></summary><div class="inner">${html}</div></details>`;
    }).join('');
  }
  function wrapTables(root) {
    $$('table', root).forEach(t => { if (!t.parentElement.classList.contains('scrollx')) { const w = document.createElement('div'); w.className = 'scrollx'; t.replaceWith(w); w.appendChild(t); } });
  }

  // ---------------------------------------------------------------- section (topic): notes + its exercises
  route(/^\/s\/([^/]+)\/([^/]+)\/(\d+)$/, async (bid, cid, si) => {
    const bk = await book(bid); const c = bk._chap[cid]; si = +si; const s = c.sections[si];
    if (!s) throw new Error('Topic not found');
    S.prog.seen[s.id] = Date.now();
    const prev = si > 0 ? `#/s/${bid}/${cid}/${si - 1}` : null, next = si < c.sections.length - 1 ? `#/s/${bid}/${cid}/${si + 1}` : null;
    app.innerHTML = `
      <div class="crumbs"><a href="#/">Home</a> › <a href="#/b/${bid}">${esc(bk.short || bk.title)}</a> › <a href="#/c/${bid}/${cid}">${esc(c.title)}</a></div>
      <h1>${esc(s.title)}</h1>
      ${s.blocks.map(b => {
        if (b.type === 'notes') return `<div class="notes">${b.html}</div>`;
        if (b.type === 'box') return `<div class="box">${b.html}</div>`;
        if (b.type === 'ex') {
          const st = exStats(b);
          return `<a class="tile" style="margin:.7rem 0" href="#/e/${bid}/${encodeURIComponent(b.id)}"><div class="lvl">${esc(b.label)}${st.done ? ` · ${st.r}/${st.total} right` : ''}</div>
            <div>${esc(b.sub || b.instr || 'Exercise')}</div><p>${b.items && b.items.length ? b.items.length + ' questions' : 'Passage'}</p>${st.done ? bar(st) : ''}</a>`;
        }
        return '';
      }).join('')}
      <div class="btns" style="justify-content:space-between;margin-top:1.5rem">
        ${prev ? `<a class="btn ghost" href="${prev}">‹ Previous topic</a>` : '<span></span>'}
        ${next ? `<a class="btn" href="${next}">Next topic ›</a>` : `<a class="btn" href="#/c/${bid}/${cid}">Back to chapter</a>`}
      </div>`;
    wrapTables(app);
    remember(`${c.title} · ${s.title}`);
  });

  // ---------------------------------------------------------------- exercise
  route(/^\/e\/([^/]+)\/(.+)$/, async (bid, eid) => {
    const bk = await book(bid); const ex = bk._ex[eid];
    if (!ex) throw new Error('Exercise not found');
    const c = bk._chap[ex._c]; const s = c.sections[ex._s];
    const allEx = c.sections.flatMap(x => x.blocks.filter(b => b.type === 'ex'));
    const idx = allEx.indexOf(ex); const nextEx = allEx[idx + 1];
    const mode = ex.mode || 'self';
    const items = exItems(ex);
    const isPassage = !(ex.items && ex.items.length);
    app.innerHTML = `
      <div class="crumbs"><a href="#/">Home</a> › <a href="#/b/${bid}">${esc(bk.short || bk.title)}</a> › <a href="#/c/${bid}/${c.id}?t=ex">${esc(c.title)}</a> › <a href="#/s/${bid}/${c.id}/${ex._s}">${esc(short(s.title))}</a></div>
      <div class="exhead"><h1>${esc(ex.label)}</h1>${ex.sub ? `<div><b>${esc(ex.sub)}</b></div>` : ''}<div class="instr">${esc(ex.instr || '')}</div>
      <div class="hint">${esc(MODE_HINT[mode] || MODE_HINT.self)}</div>${ex.note ? `<div class="hint">${esc(ex.note)}</div>` : ''}</div>
      ${ex.passage ? `<details class="passage-wrap" ${isPassage || ex.passage.length < 4000 ? 'open' : ''}><summary>${isPassage ? 'Passage' : 'Passage / table'}</summary><div class="${/<\w/.test(ex.passage) ? '' : 'passage-text'}">${ex.passage}</div></details>` : ''}
      ${ex.keytext ? `<details class="passage-wrap"><summary>Answer key (whole exercise)</summary><div>${esc(ex.keytext)}</div></details>` : ''}
      <div id="items">${items.map(it => itemHTML(ex, it, isPassage)).join('')}</div>
      <div class="sticky-foot btns">
        <button class="btn" id="checkAll">Check all</button>
        <span class="scorebox" id="score"></span>
        <span style="flex:1"></span>
        ${nextEx ? `<a class="btn ghost" href="#/e/${bid}/${encodeURIComponent(nextEx.id)}">Next ›</a>` : `<a class="btn ghost" href="#/c/${bid}/${c.id}?t=ex">Done</a>`}
      </div>`;
    wrapTables(app);
    remember(`${c.title} · ${ex.label}`);
    bindExercise(ex, items, isPassage);
  });

  function itemHTML(ex, it, isPassage) {
    const id = exKey(ex, it); const p = S.prog.items[id];
    const d = (S.prog.drafts || {})[id];
    const val = d && (!p || d.t > (p.t || 0)) ? d.v : (p ? p.a || '' : '');
    const long = isPassage || ex.mode === 'en' || ex.mode === 'la' || (it.q || '').length > 40;
    const input = long ? `<textarea class="ans" rows="${isPassage ? 8 : 2}" placeholder="${isPassage ? 'Your translation' : 'Your answer'}" autocapitalize="off" autocorrect="off" spellcheck="false">${esc(val)}</textarea>`
      : `<input class="ans" placeholder="Your answer" autocapitalize="off" autocorrect="off" spellcheck="false" value="${esc(val)}">`;
    return `<div class="item ${p && p.s ? p.s : ''}" data-id="${esc(id)}" data-n="${it.n}">
      ${isPassage ? '' : `<div class="q"><span class="n">${esc(it.lab || it.n + '.')}</span><span class="qt">${it.q}</span></div>`}
      ${input}
      <div class="act"><button class="mini check">Check</button><button class="mini reveal">Show answer</button>${p && p.s ? `<span class="pill ${p.s}">${p.s === 'r' ? 'right' : p.s === 'c' ? 'close' : 'wrong'} · tried ${p.n}×</span>` : ''}</div>
      <div class="res"></div></div>`;
  }

  function highlightKey(key, missing) {
    if (!missing || !missing.length) return esc(key);
    const miss = new Set(missing);
    return esc(key).replace(/[A-Za-zÀ-ÿāēīōūĀĒĪŌŪ'’]+/g, w => {
      const n = Marking.words(w, false)[0] || '', nl = Marking.words(w, true)[0] || '';
      return miss.has(n) || miss.has(nl) ? `<mark>${w}</mark>` : w;
    });
  }

  function resultHTML(ex, it, res, answer, saved) {
    const key = it.a || ex.a || '';
    const label = res.open ? 'No printed answer — mark it yourself' : { r: 'Right', c: 'Close — check the key', w: 'Not yet' }[res.verdict];
    const shownKey = key ? highlightKey(key, res.verdict === 'r' ? [] : res.missing) : '<i>No answer printed in the key.</i>';
    const keyBlock = (ex.mode || '').startsWith('passage') ? `<div class="key" style="white-space:pre-wrap"><b>Book</b>${shownKey}</div>` : `<div class="key"><b>Book</b>${shownKey}</div>`;
    if (res.open) {
      return `<div class="result c"><div class="verdict">${label}</div>
      <div class="over"><span>Your verdict:</span>
        <button class="mini ov" data-v="r">✓ Right</button><button class="mini ov" data-v="c">≈ Close</button><button class="mini ov" data-v="w">✗ Wrong</button>
        ${settings('aiKey') ? '<button class="mini askai">Ask Claude</button>' : '<span>Add an API key in Settings to have Claude mark these.</span>'}</div>
      <div class="aiout"></div></div>`;
    }
    return `<div class="result ${res.verdict}">
      <div class="verdict">${res.reveal ? 'Answer' : label}${res.score != null && !res.reveal && (ex.mode || '').startsWith('passage') ? ` · ${res.score}% match` : ''}${res.typos ? ' · spelling slip' : ''}</div>
      ${keyBlock}
      ${res.hint ? `<div class="small muted">${esc(res.hint)}</div>` : ''}
      <div class="over"><span>Mark it yourself:</span>
        <button class="mini ov ${saved === 'r' ? 'on' : ''}" data-v="r">✓ Right</button>
        <button class="mini ov ${saved === 'c' ? 'on' : ''}" data-v="c">≈ Close</button>
        <button class="mini ov ${saved === 'w' ? 'on' : ''}" data-v="w">✗ Wrong</button>
        ${settings('aiKey') && !res.reveal ? '<button class="mini askai">Ask Claude</button>' : ''}</div>
      <div class="aiout"></div></div>`;
  }

  function bindExercise(ex, items, isPassage) {
    const byN = {}; items.forEach(it => byN[it.n] = it);
    const score = () => { const st = exStats(ex); $('#score').textContent = st.done ? `${st.r} right · ${st.c} close · ${st.w} wrong of ${st.total}` : ''; };
    bindItems(el => ({ ex, it: byN[el.dataset.n], isPassage }), score);
  }

  // Wire up every .item in #items. resolve(el) gives {ex, it, isPassage} for that item.
  function bindItems(resolve, score) {
    score();
    function check(el, reveal) {
      const { ex, it, isPassage } = resolve(el); const id = el.dataset.id;
      const answer = $('.ans', el).value.trim();
      let res;
      const noKey = !(it.a || ex.a);
      if (reveal) res = { verdict: 'c', reveal: true, missing: [] };
      else if (noKey) res = { verdict: null, open: true, missing: [] };
      else if (ex.mode === 'self' && /derivative/i.test(ex.instr || '')) res = Marking.markDerivative(answer, it.a || '', it.q || '');
      else res = Marking.mark(answer, it.a || ex.a || '', ex.mode || 'self', (it.q || '').replace(/<[^>]+>/g, ' '));
      if (!reveal && !res.open && res.empty) { toast('Type an answer first, or tap Show answer.'); return; }
      if (res.open && !answer) { toast('Type your answer first.'); return; }
      let saved = null;
      if (!reveal && !res.open) { saved = res.verdict; record(id, res.verdict, answer, { score: res.score }); el.className = 'item ' + res.verdict; }
      $('.res', el).innerHTML = resultHTML(ex, it, res, answer, saved);
      wrapTables(el); score();
      $$('.ov', el).forEach(b => b.addEventListener('click', () => {
        record(id, b.dataset.v, $('.ans', el).value.trim(), { self: true });
        el.className = 'item ' + b.dataset.v; $$('.ov', el).forEach(x => x.classList.toggle('on', x === b)); score();
      }));
      const ai = $('.askai', el);
      if (ai) ai.addEventListener('click', async () => {
        const ans = $('.ans', el).value.trim(); if (!ans) return toast('Type an answer first.');
        ai.disabled = true; ai.textContent = 'Asking…';
        try {
          const out = await askClaude(ex, isPassage ? null : it, ans);
          $('.aiout', el).innerHTML = `<div class="ai"><b>${out.verdict === 'r' ? 'Right' : out.verdict === 'c' ? 'Close' : 'Wrong'}</b> — ${esc(out.feedback)}</div>`;
          record(id, out.verdict, ans, { ai: true }); el.className = 'item ' + out.verdict;
          $$('.ov', el).forEach(x => x.classList.toggle('on', x.dataset.v === out.verdict)); score();
        } catch (e) { toast(e.message, 4000); }
        ai.disabled = false; ai.textContent = 'Ask Claude';
      });
    }
    $$('#items .item').forEach(el => {
      const { isPassage } = resolve(el);
      $('.check', el).addEventListener('click', () => check(el));
      $('.reveal', el).addEventListener('click', () => check(el, true));
      const inp = $('.ans', el);
      let dt;
      inp.addEventListener('input', () => {
        clearTimeout(dt);
        dt = setTimeout(() => { S.prog.drafts = S.prog.drafts || {}; S.prog.drafts[el.dataset.id] = { v: inp.value, t: Date.now() }; saveProg(); }, 900);
        if (inp.tagName === 'TEXTAREA') { inp.style.height = 'auto'; inp.style.height = Math.min(inp.scrollHeight + 2, 600) + 'px'; }
      });
      inp.addEventListener('keydown', e => {
        if (e.key === 'Enter' && (inp.tagName === 'INPUT' || e.metaKey || e.ctrlKey || (!e.shiftKey && !isPassage))) {
          e.preventDefault(); check(el);
          const nx = el.nextElementSibling; while (nx && !nx.classList.contains('item')) { break; }
          const nextItem = $$('#items .item')[$$('#items .item').indexOf(el) + 1]; if (nextItem) $('.ans', nextItem).focus();
        }
      });
    });
    $('#checkAll').addEventListener('click', () => {
      let n = 0; $$('#items .item').forEach(el => { if ($('.ans', el).value.trim()) { check(el); n++; } });
      if (!n) toast('Nothing typed yet.');
    });
  }

  // A page of questions drawn from several exercises (review and mixed practice).
  function mixedPage(title, intro, pairs, tabs) {
    const keyOf = p => exKey(p.ex, p.it);
    app.innerHTML = `<h1>${esc(title)}</h1><p class="muted">${intro}</p>${tabs || ''}
      <div id="items">${pairs.map((p, i) => `<div class="mixhead crumbs" style="margin-top:1rem"><a href="#/e/${p.bid}/${encodeURIComponent(p.ex.id)}">${esc(p.bk.short || p.bk.title)} · ${esc(p.ex.label)}</a> — <i>${esc(p.ex.sub || p.ex.instr || '')}</i></div>`
        + (p.isPassage && p.ex.passage ? `<details class="passage-wrap"><summary>Passage</summary><div>${p.ex.passage}</div></details>` : '')
        + itemHTML(p.ex, p.it, p.isPassage).replace('<div class="item', `<div data-k="${i}" class="item`)).join('')}</div>
      <div class="sticky-foot btns"><button class="btn" id="checkAll">Check all</button><span class="scorebox" id="score"></span></div>`;
    wrapTables(app);
    const score = () => {
      let r = 0, c = 0, w = 0, done = 0;
      $$('#items .item').forEach(el => { if (el.classList.contains('r')) r++; else if (el.classList.contains('c')) c++; else if (el.classList.contains('w')) w++; });
      $('#score').textContent = `${r} right · ${c} close · ${w} wrong`;
    };
    $$('#items .item').forEach(el => el.className = 'item');
    bindItems(el => pairs[+el.dataset.k], score);
  }

  async function pairsFromKeys(keys) {
    const out = [];
    for (const k of keys) {
      const b = S.index.books.find(x => k.startsWith(x.id + '-')); if (!b) continue;
      const bk = await book(b.id); const exId = k.split('#')[0]; const ex = bk._ex[exId]; if (!ex) continue;
      const its = exItems(ex); const it = its.find(i => exKey(ex, i) === k); if (!it) continue;
      out.push({ bid: b.id, bk, ex, it, isPassage: !(ex.items && ex.items.length) });
    }
    return out;
  }

  // mixed practice: up to 12 questions from a chapter or book, unanswered and weak ones first
  route(/^\/drill\/([^/]+)(?:\/([^/]+))?$/, async (bid, cid) => {
    const bk = await book(bid);
    const pool = [];
    for (const c of bk.chapters) {
      if (cid && c.id !== cid) continue;
      for (const s of c.sections) for (const ex of s.blocks) {
        if (ex.type !== 'ex' || !(ex.items && ex.items.length)) continue;
        for (const it of ex.items) {
          const p = S.prog.items[exKey(ex, it)];
          const w = !p ? 1 : p.s === 'w' ? 0 : p.s === 'c' ? 0.5 : 2 + (p.box || 0);
          pool.push({ w: w + Math.random() * 1.5, bid, bk, ex, it, isPassage: false });
        }
      }
    }
    pool.sort((a, b) => a.w - b.w);
    const pick = pool.slice(0, 12).sort(() => Math.random() - .5);
    const where = cid ? bk._chap[cid].title : bk.title;
    mixedPage('Mixed practice', `${esc(where)}: ${pick.length} questions from different exercises, ones you haven't done or got wrong first. <button class="mini" id="newSet">New set</button>`, pick);
    $('#newSet').addEventListener('click', () => { render(); window.scrollTo(0, 0); });
  });

  // ---------------------------------------------------------------- review
  route(/^\/review$/, async () => {
    const keys = dueItems();
    if (!keys.length) {
      app.innerHTML = `<h1>Review</h1><div class="seg"><a class="on" href="#/review">Questions</a><a href="#/vocab/all/due">Vocab due (${dueVocab()})</a></div><div class="card"><p>Nothing due. Questions you get wrong or close come back here on a spaced schedule (1, 3, 7, 16 days…), and drop out once you get them right twice.</p></div>`;
      return;
    }
    app.innerHTML = `<p class="muted center pad">Gathering ${keys.length} questions…</p>`;
    const pairs = (await pairsFromKeys(keys.slice(0, 25)));
    mixedPage('Review', `${keys.length} question${keys.length > 1 ? 's' : ''} due${keys.length > 25 ? ' (first 25 shown)' : ''}. Your last answer is filled in: fix it and check again.`, pairs,
      `<div class="seg"><a class="on" href="#/review">Questions</a><a href="#/vocab/all/due">Vocab due (${dueVocab()})</a></div>`);
  });

  // ---------------------------------------------------------------- revision boxes (all checkpoints/summaries in a book)
  route(/^\/cards\/([^/]+)$/, async (bid) => {
    const bk = await book(bid);
    const cards = [];
    bk.chapters.forEach(c => c.sections.forEach((s, i) => s.blocks.forEach(b => { if (b.type === 'box') cards.push({ c, s, i, b }); })));
    app.innerHTML = `<div class="crumbs"><a href="#/">Home</a> › <a href="#/b/${bid}">${esc(bk.short || bk.title)}</a></div>
      <h1>Revision boxes</h1>
      <div class="seg"><a href="#/b/${bid}">Chapters</a><a class="on" href="#/cards/${bid}">Revision boxes</a><a href="#/vocab/${bid}/all">Vocab</a></div>
      ${cards.length ? cards.map(x => `<div class="box"><div class="crumbs"><a href="#/s/${bid}/${x.c.id}/${x.i}">${esc(x.c.title)} · ${esc(x.s.title)}</a></div>${x.b.html}</div>`).join('')
        : '<p class="muted">This book has no boxed summaries. Use Quick look for its notes.</p>'}`;
    wrapTables(app);
  });

  // ---------------------------------------------------------------- quick look (all books)
  route(/^\/revise(?:\?q=(.*))?$/, async (q) => {
    app.innerHTML = `<h1>Quick look</h1>
      <input class="search" id="qs" type="search" placeholder="Search topics in every book, e.g. ablative absolute, gerundive, cum" value="${esc(q || '')}">
      <div id="qres"><p class="muted center pad">Loading the books…</p></div>`;
    for (const b of S.index.books) await book(b.id);
    const topics = [];
    for (const b of S.index.books) {
      const bk = S.books[b.id];
      bk.chapters.forEach(c => c.sections.forEach((s, i) => {
        const html = s.blocks.filter(x => x.type === 'notes' || x.type === 'box').map(x => x.html).join(' ');
        if (!html.replace(/<[^>]+>/g, '').trim()) return;
        topics.push({ b, c, s, i, title: s.title, text: html.replace(/<img[^>]*>/g, '').replace(/<[^>]+>/g, ' ').toLowerCase() });
      }));
    }
    const show = term => {
      const t = (term || '').toLowerCase().trim();
      let list = topics;
      if (t) {
        list = topics.filter(x => x.title.toLowerCase().includes(t) || x.text.includes(t));
        list.sort((a, b) => (b.title.toLowerCase().includes(t)) - (a.title.toLowerCase().includes(t)));
      }
      const byBook = {}; list.slice(0, 400).forEach(x => (byBook[x.b.id] = byBook[x.b.id] || []).push(x));
      $('#qres').innerHTML = list.length ? Object.values(byBook).map(arr => `<h2>${esc(arr[0].b.title)}</h2><ul class="list">${arr.map(x =>
        `<li><a href="#/s/${x.b.id}/${x.c.id}/${x.i}"><span class="grow">${esc(x.title)}</span><span class="meta">${esc(x.c.title)}</span></a></li>`).join('')}</ul>`).join('')
        : '<p class="muted">No topics match.</p>';
    };
    show(q);
    $('#qs').addEventListener('input', e => { show(e.target.value); history.replaceState(null, '', '#/revise?q=' + encodeURIComponent(e.target.value)); });
  });

  // ---------------------------------------------------------------- vocab
  function vocabIntro(bid, c) {
    const words = c.vocab; let known = 0;
    words.forEach(w => { const v = S.prog.vocab[w.id]; if (v && v.box >= 3) known++; });
    return `<div class="card"><p><b>${words.length}</b> words · <b>${known}</b> secure</p>
      <div class="btns"><a class="btn" href="#/vocab/${bid}/${c.id}?d=le">Latin → English</a><a class="btn ghost" href="#/vocab/${bid}/${c.id}?d=el">English → Latin</a><a class="btn ghost" href="#/vocab/${bid}/${c.id}?d=fl">Flip cards</a></div></div>
      <ul class="list">${words.map(w => { const v = S.prog.vocab[w.id]; return `<li><div class="row"><span class="grow"><b>${esc(w.la)}</b></span><span class="small">${esc(w.en)}</span>${v ? `<span class="pill ${v.box >= 3 ? 'r' : v.box ? 'c' : 'w'}">${v.box >= 3 ? '✓' : v.box}</span>` : ''}</div></li>`; }).join('')}</ul>`;
  }

  route(/^\/vocab\/([^/]+)\/([^/?]+)(?:\?d=(\w+))?$/, async (bid, cid, dir) => {
    // gather words
    let words = [], title = '';
    const bids = bid === 'all' ? S.index.books.map(b => b.id) : [bid];
    for (const b of bids) {
      const bk = await book(b);
      for (const c of bk.chapters) if (cid === 'all' || cid === 'due' || c.id === cid) words.push(...c.vocab.map(w => Object.assign({ _c: c.title, _b: bk.short }, w)));
      title = bid === 'all' ? 'All books' : (cid === 'all' ? bk.title : bk._chap[cid].title);
    }
    // de-duplicate the same headword across lists
    const seenW = new Set(); words = words.filter(w => { const k = w.la + '|' + w.en; if (seenW.has(k)) return false; seenW.add(k); return true; });
    const now = Date.now();
    if (cid === 'due') words = words.filter(w => { const v = S.prog.vocab[w.id]; return v && (v.due || 0) <= now && v.box < 5; });
    if (!dir) {
      app.innerHTML = `<h1>Vocab · ${esc(title)}</h1><div class="card"><p>${words.length} words${cid === 'due' ? ' due' : ''}.</p>
        <div class="btns"><a class="btn" href="#/vocab/${bid}/${cid}?d=le">Latin → English</a><a class="btn ghost" href="#/vocab/${bid}/${cid}?d=el">English → Latin</a><a class="btn ghost" href="#/vocab/${bid}/${cid}?d=fl">Flip cards</a></div></div>`;
      return;
    }
    // session: due first, then unseen, then the rest; 20 at a time
    const score = w => { const v = S.prog.vocab[w.id]; if (!v) return 1; if ((v.due || 0) <= now) return 0; return 2 + v.box; };
    const pool = words.slice().sort((a, b) => score(a) - score(b) || Math.random() - .5).slice(0, 20);
    if (!pool.length) { app.innerHTML = `<h1>Vocab</h1><p class="muted">No words here yet.</p>`; return; }
    let i = 0, right = 0;
    const recordV = (w, ok) => {
      const v = S.prog.vocab[w.id] || { box: 0 };
      v.box = ok === 'r' ? Math.min(v.box + 1, 6) : ok === 'c' ? Math.max(v.box, 1) : 0;
      v.due = Date.now() + BOXDAYS[v.box] * DAY; v.t = Date.now(); S.prog.vocab[w.id] = v; saveProg();
    };
    const latinHead = la => la.replace(/\s*\(.*$/, '');
    const step = () => {
      if (i >= pool.length) {
        app.innerHTML = `<h1>Vocab · ${esc(title)}</h1><div class="card center"><p style="font-size:1.4rem">${right} / ${pool.length}</p>
          <div class="btns" style="justify-content:center"><button class="btn" id="again">Another 20</button><a class="btn ghost" href="#/">Home</a></div></div>`;
        $('#again').addEventListener('click', () => render());
        return;
      }
      const w = pool[i];
      const front = dir === 'el' ? w.en : w.la, back = dir === 'el' ? w.la : w.en;
      app.innerHTML = `<div class="crumbs">${esc(w._b || '')} · ${esc(w._c || title)}</div>
        <div class="progress-line">${i + 1} of ${pool.length} · ${right} right</div>
        <div class="card flash"><div class="front">${esc(front)}</div><div class="back" id="back" hidden>${esc(back)}</div><div id="vres"></div></div>
        ${dir === 'fl' ? `<div class="btns" style="justify-content:center"><button class="btn" id="flip">Show</button></div>
          <div class="btns" id="grade" style="justify-content:center" hidden><button class="btn ghost" data-v="w">✗ Didn't know</button><button class="btn ghost" data-v="c">≈ Nearly</button><button class="btn" data-v="r">✓ Knew it</button></div>`
          : `<form id="vf"><input class="ans" id="va" placeholder="${dir === 'el' ? 'Latin word' : 'English meaning'}" autocapitalize="off" autocorrect="off" spellcheck="false" autofocus>
          <div class="btns" style="margin-top:.6rem"><button class="btn">Check</button><button type="button" class="btn ghost" id="skip">Show</button></div></form>`}`;
      if (dir === 'fl') {
        $('#flip').addEventListener('click', () => { $('#back').hidden = false; $('#flip').hidden = true; $('#grade').hidden = false; });
        $$('#grade button').forEach(b => b.addEventListener('click', () => { recordV(w, b.dataset.v); if (b.dataset.v === 'r') right++; i++; step(); }));
      } else {
        const done = (v) => {
          $('#back').hidden = false; recordV(w, v); if (v === 'r') right++;
          $('#vres').innerHTML = `<div class="result ${v}" style="margin-top:1rem"><div class="verdict">${v === 'r' ? 'Right' : v === 'c' ? 'Close' : 'Not yet'}</div>
            <div class="over"><span>Override:</span><button class="mini" data-v="r">✓</button><button class="mini" data-v="w">✗</button></div></div>`;
          $$('#vres .mini').forEach(b => b.addEventListener('click', () => { if (v === 'r') right--; if (b.dataset.v === 'r') right++; recordV(w, b.dataset.v); i++; step(); }));
          $('#vf button').textContent = 'Next'; $('#vf').onsubmit = e => { e.preventDefault(); i++; step(); };
        };
        $('#vf').onsubmit = e => {
          e.preventDefault(); const a = $('#va').value.trim(); if (!a) return;
          const res = Marking.markVocab(a, dir === 'el' ? latinHead(w.la) : w.en, dir === 'el');
          done(res.verdict);
        };
        $('#skip').addEventListener('click', () => done('w'));
        setTimeout(() => $('#va') && $('#va').focus(), 50);
      }
    };
    step();
  });

  // ---------------------------------------------------------------- settings
  route(/^\/settings$/, async () => {
    app.innerHTML = `<h1>Settings</h1>
      <div class="card"><h3 style="margin-top:0">Sync between devices</h3>
        <p class="small">Progress saves on this device straight away. To share it with your phone, iPad and laptop, paste a GitHub token that can only touch gists. Make one at GitHub → Settings → Developer settings → Personal access tokens → <b>Tokens (classic)</b> → Generate new token, tick <b>gist</b> only, no expiry. Paste the same token on each device.</p>
        <div class="field"><label for="gh">GitHub token (gist scope)</label><input id="gh" type="password" value="${esc(settings('ghToken', ''))}" placeholder="ghp_…" autocomplete="off"></div>
        <div class="btns"><button class="btn" id="saveGh">Save and sync now</button><span class="small muted" id="syncInfo">${Sync.on() ? 'Last synced ' + (Sync.lastOk ? new Date(Sync.lastOk).toLocaleString() : 'never') : 'Not set up'}</span></div></div>
      <div class="card"><h3 style="margin-top:0">Marking with Claude (optional)</h3>
        <p class="small">The app marks against the book's answers on its own. For translations, an Anthropic API key adds an "Ask Claude" button that judges alternative wordings the key doesn't list. The key stays on this device.</p>
        <div class="field"><label for="ai">Anthropic API key</label><input id="ai" type="password" value="${esc(settings('aiKey', ''))}" placeholder="sk-ant-…" autocomplete="off"></div>
        <div class="field"><label for="aim">Model</label><input id="aim" value="${esc(settings('aiModel', 'claude-haiku-5-5'))}"></div>
        <button class="btn" id="saveAi">Save</button></div>
      <div class="card"><h3 style="margin-top:0">Reading</h3>
        <div class="field"><label for="fs">Text size: <span id="fsv">${settings('fs', 17)}</span>px</label><input id="fs" type="range" min="14" max="22" value="${settings('fs', 17)}"></div></div>
      <div class="card"><h3 style="margin-top:0">Your progress</h3>
        <p class="small">${Object.keys(S.prog.items).length} answers and ${Object.keys(S.prog.vocab).length} words recorded.</p>
        <div class="btns"><button class="btn ghost" id="exp">Download a backup</button><label class="btn ghost">Restore a backup<input type="file" id="imp" accept="application/json" hidden></label>
        <button class="btn ghost" id="lock">Lock this device</button></div></div>
      <p class="small muted center">Content version ${esc(S.meta.version)}</p>`;
    $('#saveGh').addEventListener('click', async () => {
      S.settings.ghToken = $('#gh').value.trim(); S.settings.gistId = null; saveSettings();
      if (!S.settings.ghToken) { Sync.dot(); return toast('Sync turned off.'); }
      toast('Syncing…'); await Sync.pull(); await Sync.push();
      $('#syncInfo').textContent = $('#syncDot').className === 'ok' ? 'Synced just now' : 'Sync failed — check the token has the gist box ticked.';
    });
    $('#saveAi').addEventListener('click', () => { S.settings.aiKey = $('#ai').value.trim(); S.settings.aiModel = $('#aim').value.trim() || 'claude-haiku-5-5'; saveSettings(); toast('Saved.'); });
    $('#fs').addEventListener('input', e => { S.settings.fs = +e.target.value; $('#fsv').textContent = e.target.value; document.documentElement.style.setProperty('--fs', e.target.value + 'px'); saveSettings(); });
    $('#exp').addEventListener('click', () => {
      const a = document.createElement('a'); a.href = URL.createObjectURL(new Blob([JSON.stringify(S.prog)], { type: 'application/json' }));
      a.download = 'latinbeyond-progress-' + new Date().toISOString().slice(0, 10) + '.json'; a.click();
    });
    $('#imp').addEventListener('change', async e => {
      const f = e.target.files[0]; if (!f) return;
      try { Sync.merge(JSON.parse(await f.text())); saveProg(); toast('Backup merged in.'); render(); } catch (err) { toast('That file is not a backup.'); }
    });
    $('#lock').addEventListener('click', () => { LS.del('pw'); S.key = null; S.books = {}; location.hash = '#/'; render(); });
  });

  // ---------------------------------------------------------------- boot
  (async function boot() {
    if ('serviceWorker' in navigator && location.protocol === 'https:') navigator.serviceWorker.register('sw.js').catch(() => { });
    Sync.dot();
    const pw = LS.get('pw', null);
    if (pw) {
      try { if (await unlock(pw)) return afterUnlock(); } catch (e) { console.warn(e); }
    }
    renderLock();
  })();
})();
