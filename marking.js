/* Latin Beyond: answer marking.
 * Compares a typed answer with the book's key and returns
 * { verdict: 'r' | 'c' | 'w', score, missing: [key words not found], extra: [typed words not in key] }.
 * Latin answers ignore word order (Latin word order is free); English answers
 * accept any of the alternatives the key gives with a slash.
 */
(function (root) {
  'use strict';

  const ARTICLES = new Set(['the', 'a', 'an']);
  const ABBR = {
    nom: 'nominative', acc: 'accusative', gen: 'genitive', dat: 'dative', abl: 'ablative', voc: 'vocative', loc: 'locative',
    sg: 'singular', sing: 'singular', pl: 'plural', plur: 'plural',
    m: 'masculine', masc: 'masculine', f: 'feminine', fem: 'feminine', n: 'neuter', neut: 'neuter',
    '1st': 'first', '2nd': 'second', '3rd': 'third', '4th': 'fourth', '5th': 'fifth',
    pres: 'present', impf: 'imperfect', imperf: 'imperfect', fut: 'future', perf: 'perfect', plupf: 'pluperfect', plup: 'pluperfect',
    subj: 'subjunctive', indic: 'indicative', inf: 'infinitive', imp: 'imperative', imperat: 'imperative',
    act: 'active', pass: 'passive', ppp: 'perfect passive participle', pap: 'present active participle',
    shall: 'will', shan: 'will', "won't": 'will not', "don't": 'do not', "doesn't": 'does not', "didn't": 'did not',
    "can't": 'cannot', "isn't": 'is not', "aren't": 'are not', "wasn't": 'was not', "weren't": 'were not',
    "i'm": 'i am', "you're": 'you are', "we're": 'we are', "they're": 'they are', "it's": 'it is', "he's": 'he is',
    "she's": 'she is', "i'll": 'i will', "we'll": 'we will', "you'll": 'you will', "they'll": 'they will',
    "haven't": 'have not', "hasn't": 'has not', "hadn't": 'had not', "couldn't": 'could not', "wouldn't": 'would not',
    "shouldn't": 'should not', "mustn't": 'must not', 'can not': 'cannot', '&': 'and'
  };

  function base(s) {
    return String(s || '')
      .normalize('NFD').replace(/[̀-ͯ]/g, '')
      .replace(/<[^>]+>/g, ' ')
      .replace(/[‘’`´]/g, "'").replace(/[“”]/g, '"')
      .replace(/[–—]/g, ' ')
      .toLowerCase();
  }

  // drop "(sg)", "(pl)", "(m)", "(lit. ...)" style notes; keep their words optional
  function stripNotes(s) {
    return s.replace(/\((?:sg|pl|singular|plural|m|f|n|masc|fem|lit\.?[^)]*|or [^)]*|i\.e\.[^)]*)\)/g, ' ');
  }

  function words(s, latin) {
    let t = stripNotes(base(s)).replace(/\s*\/\s*/g, '/');
    if (latin) t = t.replace(/j/g, 'i').replace(/v/g, 'u');
    t = t.replace(/[^a-z0-9'\/\s-]/g, ' ').replace(/(^|\s)'|'(\s|$)/g, ' ').replace(/-/g, latin ? '' : ' ');
    let out = [];
    for (let w of t.split(/\s+/)) {
      if (!w) continue;
      if (!latin && ABBR[w]) { out.push(...ABBR[w].split(' ')); continue; }
      if (!latin && /'s$/.test(w)) { out.push(w.slice(0, -2)); continue; }
      out.push(w);
    }
    return out;
  }

  // Build key variants: "greet/are greeting" -> ["greet", "are greeting"] style choices.
  const AUX = new Set(['is', 'are', 'am', 'was', 'were', 'will', 'has', 'have', 'had', 'be', 'being', 'been', 'do', 'does', 'did', 'would', 'should', 'may', 'might', 'could', 'used', 'kept']);

  function variants(key, latin) {
    const toks = words(key, latin);
    let vs = [[]];
    for (let i = 0; i < toks.length; i++) {
      const t = toks[i];
      if (t.includes('/')) {
        const opts = t.split('/').filter(Boolean).map(o => [o]);
        // "greet/are greeting": the auxiliary option takes the next word with it
        const nxt = toks[i + 1];
        let consumed = false;
        if (nxt && !nxt.includes('/') && opts.some(o => AUX.has(o[0]))) {
          for (const o of opts) if (AUX.has(o[0])) o.push(nxt);
          consumed = true;
        }
        const next = [];
        for (const v of vs) for (const o of opts) next.push(v.concat(o));
        vs = next.slice(0, 96);
        if (consumed) i++;
      } else {
        for (const v of vs) v.push(t);
      }
    }
    return vs;
  }

  function bag(arr) { const m = new Map(); for (const w of arr) m.set(w, (m.get(w) || 0) + 1); return m; }

  function f1(user, key) {
    if (!user.length && !key.length) return { f: 1, missing: [], extra: [] };
    const ku = bag(key), uu = bag(user);
    let hit = 0;
    const missing = [], extra = [];
    for (const [w, n] of ku) {
      const m = Math.min(n, uu.get(w) || 0); hit += m;
      for (let i = m; i < n; i++) missing.push(w);
    }
    for (const [w, n] of uu) { const m = Math.min(n, ku.get(w) || 0); for (let i = m; i < n; i++) extra.push(w); }
    const p = user.length ? hit / user.length : 0, r = key.length ? hit / key.length : 0;
    return { f: p + r ? (2 * p * r) / (p + r) : 0, missing, extra };
  }

  function lcsRatio(a, b) {
    if (!a.length || !b.length) return 0;
    const dp = new Array(b.length + 1).fill(0);
    for (let i = 1; i <= a.length; i++) {
      let prev = 0;
      for (let j = 1; j <= b.length; j++) {
        const tmp = dp[j];
        dp[j] = a[i - 1] === b[j - 1] ? prev + 1 : Math.max(dp[j], dp[j - 1]);
        prev = tmp;
      }
    }
    return (2 * dp[b.length]) / (a.length + b.length);
  }

  // Close spellings count (one slip in a long word) so that a typo is "close", not "wrong".
  function near(a, b) {
    if (a === b) return true;
    if (Math.abs(a.length - b.length) > 1 || Math.min(a.length, b.length) < 5) return false;
    let i = 0, j = 0, d = 0;
    while (i < a.length && j < b.length) {
      if (a[i] === b[j]) { i++; j++; continue; }
      if (++d > 1) return false;
      if (a.length > b.length) i++; else if (b.length > a.length) j++; else { i++; j++; }
    }
    return d + (a.length - i) + (b.length - j) <= 1;
  }

  function softenTypos(user, key) {
    const ks = new Set(key);
    let typos = 0;
    const u = user.map(w => {
      if (ks.has(w)) return w;
      for (const k of ks) if (near(w, k)) { typos++; return k; }
      return w;
    });
    return { u, typos };
  }

  /**
   * mark(answer, key, mode, question)
   * mode: 'la' (Latin answer), 'en' (English translation), 'short' (labels such as case/number),
   *       'self' (shown for self-marking but still compared), 'passage-en', 'passage-la'.
   */
  function mark(answer, key, mode, question) {
    const mixed = /\s—\s/.test(String(key));
    const latin = !mixed && (mode === 'la' || mode === 'passage-la');
    if (!String(answer || '').trim()) return { verdict: 'w', score: 0, missing: [], extra: [], empty: true };
    // the key often repeats the Latin word from the question ("puella: nominative") — don't require it
    const qset = new Set(mode === 'short' || mode === 'en' || mode === 'self' ? words(question || '', false) : []);
    // the answer may itself give slash alternatives ("he/she/it walks"): try each reading
    const rawUsers = variants(answer, latin).slice(0, 24);
    const keep = w => !ARTICLES.has(w) && !qset.has(w);
    let best = { f: -1 };
    for (const v0 of variants(key, latin)) for (const u0 of rawUsers) {
      let v = v0, user = u0;
      if (!latin) {
        const vf = v0.filter(keep);
        // a one-word key such as "in" or "a" must not be filtered away
        if (vf.length) { v = vf; user = u0.filter(keep); }
      }
      if (!v.length) continue;
      const soft = softenTypos(user, v);
      const r = f1(soft.u, v);
      const order = latin || mixed ? 1 : lcsRatio(soft.u, v);
      const score = latin || mixed ? r.f : 0.8 * r.f + 0.2 * order;
      if (score > best.f) best = { f: score, missing: r.missing, extra: r.extra, typos: soft.typos, raw: r.f };
    }
    if (best.f < 0) return { verdict: 'c', score: 0, missing: [], extra: [], unknown: true };
    const long = mode.startsWith('passage');
    let verdict;
    if (long) verdict = best.raw >= 0.85 ? 'r' : best.raw >= 0.55 ? 'c' : 'w';
    else if (best.raw === 1 && best.f > 0.97 && !best.typos) verdict = 'r';
    else if (best.raw >= 0.75 || (best.raw === 1 && best.typos)) verdict = 'c';
    else verdict = 'w';
    return { verdict, score: Math.round(best.f * 100), missing: best.missing, extra: best.extra, typos: best.typos };
  }

  // Derivatives: any English word sharing the Latin stem's opening letters passes.
  function markDerivative(answer, key, question) {
    const a = base(answer).replace(/[^a-z ,\/]/g, ' ').trim();
    if (!a) return { verdict: 'w', score: 0, missing: [], extra: [], empty: true };
    const q = base(question).replace(/<[^>]+>/g, '').replace(/[^a-z ]/g, ' ').trim().split(/\s+/)[0] || '';
    const stem = q.slice(0, Math.max(3, Math.min(4, q.length - 2)));
    const keyWords = words(key, false);
    const ans = a.split(/[\s,\/]+/).filter(Boolean);
    if (ans.some(w => keyWords.includes(w))) return { verdict: 'r', score: 100, missing: [], extra: [] };
    if (stem && ans.some(w => w.startsWith(stem.slice(0, 3)))) return { verdict: 'c', score: 70, missing: [], extra: [], hint: 'Looks like a derivative — check it against the key.' };
    return { verdict: 'w', score: 0, missing: keyWords, extra: ans };
  }

  // Vocabulary: the answer must match one of the meanings the book gives.
  function markVocab(answer, meanings, latinTarget) {
    const a = words(answer, latinTarget).filter(w => latinTarget || !ARTICLES.has(w));
    if (!a.length) return { verdict: 'w', empty: true };
    if (latinTarget) {
      const head = words(String(meanings).split(/[\s,(]/)[0], true);
      if (a.length === 1) {
        const ok = head[0] === a[0] ? 'r' : near(head[0] || '', a[0]) ? 'c' : 'w';
        return { verdict: ok, score: ok === 'r' ? 100 : ok === 'c' ? 80 : 0 };
      }
    }
    const opts = String(meanings).replace(/\([^)]*\)/g, ' ').split(/[,;]| or /).map(s => s.trim()).filter(Boolean);
    let best = 0;
    for (const o of opts) {
      let k = words(o, latinTarget).filter(w => latinTarget || !ARTICLES.has(w));
      if (!latinTarget) {
        const kk = k.filter(w => w !== 'i' && w !== 'to'); const aa = a.filter(w => w !== 'i' && w !== 'to');
        if (kk.length && aa.length) k = kk;
        const r = f1(softenTypos(aa.length ? aa : a, k).u, k).f; if (r > best) best = r;
      } else {
        const r = f1(softenTypos(a, k).u, k).f; if (r > best) best = r;
      }
    }
    return { verdict: best >= 0.99 ? 'r' : best >= 0.6 ? 'c' : 'w', score: Math.round(best * 100) };
  }

  const api = { mark, markDerivative, markVocab, words, variants };
  if (typeof module !== 'undefined') module.exports = api; else root.Marking = api;
})(this);
