/* Desert Sunlight Project — unified client-side search. Reads search/index.json,
   which tools/build_search_index.py builds from the data files already in this repository. */
(function () {
  var form = document.getElementById('s-form');
  if (!form) return;
  var input = document.getElementById('q');
  var clearBtn = document.getElementById('s-clear');
  var pills = Array.prototype.slice.call(document.querySelectorAll('#s-pills button[data-ds]'));
  var sortSel = document.getElementById('s-sort');
  var status = document.getElementById('s-status');
  var list = document.getElementById('s-results');
  var more = document.getElementById('s-more');
  var exList = document.getElementById('s-ex-list');
  var coverage = document.getElementById('s-coverage');
  var PAGE = 25;
  var DS_NAMES = { all: 'All', medicare: 'Medicare DMEPOS', grants: 'USASpending', civic: 'Civic Watch', ai: 'AI Legislation', projects: 'Projects' };
  var EXAMPLES = ['Mesa', 'Phoenix', 'Scottsdale', 'Tucson', 'Security Building', 'data center'];

  var records = [];
  var counts = {};
  var state = { q: '', ds: 'all', sort: 'relevance', shown: PAGE };

  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function fold(s) {
    s = String(s == null ? '' : s).toLowerCase();
    if (s.normalize) s = s.normalize('NFD').replace(/[\u0300-\u036f]/g, '');
    return s.replace(/[\u2018\u2019]/g, "'").replace(/[\u201c\u201d]/g, '"');
  }
  function money(v) {
    var neg = v < 0;
    var a = Math.abs(v);
    var s = a >= 100 ? Math.round(a).toLocaleString('en-US') : a.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return (neg ? '-' : '') + '$' + s;
  }
  function fmt(n) { return Number(n).toLocaleString('en-US'); }

  function tokens(q) {
    return fold(q).split(/\s+/).map(function (t) { return t.replace(/^["'.,;:()]+|["'.,;:()]+$/g, ''); }).filter(Boolean);
  }

  function score(r, q, toks) {
    var t = r._t, s = 0;
    if (t === q) s += 120;
    else if (t.indexOf(q) === 0) s += 70;
    else if (t.indexOf(q) !== -1) s += 45;
    if (r._c === q) s += 40;
    if (r.z && r.z === q) s += 40;
    toks.forEach(function (w) {
      if (t.indexOf(w) !== -1) s += 8;
      if (r._c === w) s += 6;
    });
    return s;
  }

  function matches(r, toks) {
    for (var i = 0; i < toks.length; i++) if (r._k.indexOf(toks[i]) === -1) return false;
    return true;
  }

  function highlight(text, toks) {
    var out = esc(text);
    if (!toks.length) return out;
    // Highlight on the escaped text; tokens are plain words.
    var safe = toks.filter(function (t) { return t.length > 1 || /^\d$/.test(t); }).map(function (t) {
      return esc(t).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    });
    if (!safe.length) return out;
    var re = new RegExp('(' + safe.join('|') + ')', 'gi');
    return out.replace(/(<[^>]*>)|([^<]+)/g, function (m, tag, txt) {
      return tag ? tag : txt.replace(re, '<mark>$1</mark>');
    });
  }

  function card(r, toks) {
    var h = '<li class="s-card" data-d="' + r.d + '">';
    h += '<span class="s-badge" data-d="' + r.d + '">' + esc(r.dl) + '</span>';
    var ext = r.ext ? ' rel="noopener"' : '';
    h += '<h3><a href="' + esc(r.u) + '"' + ext + '>' + highlight(r.t, toks) + '</a></h3>';
    var where = [];
    if (r.a) where.push(r.a);
    var cz = [r.c, r.z].filter(Boolean).join(' ');
    if (cz) where.push(cz + (r.co ? ', Arizona' : ''));
    if (r.co) where.push(r.co);
    if (r.id) where.push(r.id);
    if (where.length) h += '<p class="s-where">' + highlight(where.join(' · '), toks) + '</p>';
    if (r.m) h += '<p class="s-where">' + highlight(r.m, toks) + '</p>';
    var facts = [];
    if (r.amt != null && (r.d === 'medicare' || r.d === 'grants')) facts.push('<li><span class="s-amt">' + money(r.amt) + '</span> ' + esc(r.al) + '</li>');
    if (r.at) facts.push('<li><span class="s-amt">Amount:</span> ' + esc(r.at) + '</li>');
    if (r.bm) facts.push('<li>' + esc(r.bm) + '</li>');
    if (r.st) facts.push('<li>' + esc(r.st) + '</li>');
    if (facts.length) h += '<ul class="s-facts">' + facts.join('') + '</ul>';
    if (r.sn) h += '<p class="s-snip">' + highlight(r.sn, toks) + '</p>';
    h += '<p class="s-links"><a href="' + esc(r.u) + '"' + ext + '>' + esc(r.ul) + '</a>';
    if (r.p) h += '<a href="' + esc(r.p) + '" rel="noopener">' + esc(r.pl || 'Source record') + '</a>';
    h += '</p></li>';
    return h;
  }

  function current() {
    var toks = tokens(state.q);
    var q = toks.join(' ');
    var pool = records.filter(function (r) { return state.ds === 'all' || r.d === state.ds; });
    var res;
    if (toks.length) {
      res = pool.filter(function (r) { return matches(r, toks); });
      res.forEach(function (r) { r._s = score(r, q, toks); });
    } else {
      res = pool.slice();
      res.forEach(function (r) { r._s = 0; });
    }
    var byTitle = function (a, b) { return a._t < b._t ? -1 : a._t > b._t ? 1 : 0; };
    if (state.sort === 'amount') {
      res.sort(function (a, b) {
        var x = a.amt, y = b.amt;
        if (x == null && y == null) return byTitle(a, b);
        if (x == null) return 1;
        if (y == null) return -1;
        return y - x || byTitle(a, b);
      });
    } else if (state.sort === 'az') {
      res.sort(byTitle);
    } else {
      res.sort(function (a, b) { return b._s - a._s || ((b.amt || 0) - (a.amt || 0)) || byTitle(a, b); });
    }
    return { res: res, toks: toks, pool: pool.length };
  }

  function breakdown(res) {
    var n = {};
    res.forEach(function (r) { n[r.d] = (n[r.d] || 0) + 1; });
    return ['medicare', 'grants', 'civic', 'ai', 'projects'].filter(function (d) { return n[d]; })
      .map(function (d) { return DS_NAMES[d] + ' ' + fmt(n[d]); }).join(' · ');
  }

  function render() {
    var c = current();
    var res = c.res;
    var toks = c.toks;
    var hasQ = toks.length > 0;
    var browse = !hasQ && state.ds !== 'all';
    clearBtn.hidden = !input.value;

    pills.forEach(function (b) {
      var d = b.getAttribute('data-ds');
      b.setAttribute('aria-pressed', String(d === state.ds));
      var base = hasQ ? records.filter(function (r) { return (d === 'all' || r.d === d) && matches(r, toks); }).length : (d === 'all' ? counts.all : counts[d]);
      b.innerHTML = esc(DS_NAMES[d]) + ' <span class="n">(' + fmt(base || 0) + ')</span>';
    });

    if (!hasQ && !browse) {
      list.innerHTML = '';
      more.hidden = true;
      status.textContent = 'Type a name, address, city, ZIP code, agency or keyword, or choose a dataset to browse all of its records. ' + fmt(counts.all) + ' records are indexed.';
      syncUrl();
      return;
    }
    if (!res.length) {
      list.innerHTML = '<li class="s-empty">No records match “' + esc(state.q) + '”' + (state.ds !== 'all' ? ' in ' + esc(DS_NAMES[state.ds]) : '') + '. Try fewer words, a city or a ZIP code' + (state.ds !== 'all' ? ', or choose All' : '') + '.</li>';
      more.hidden = true;
      status.textContent = '0 results' + (hasQ ? ' for “' + state.q + '”' : '') + (state.ds !== 'all' ? ' in ' + DS_NAMES[state.ds] : '') + '.';
      syncUrl();
      return;
    }
    var shown = Math.min(state.shown, res.length);
    list.innerHTML = res.slice(0, shown).map(function (r) { return card(r, toks); }).join('');
    more.hidden = shown >= res.length;
    var msg = fmt(res.length) + ' result' + (res.length === 1 ? '' : 's');
    if (hasQ) msg += ' for “' + state.q + '”';
    if (state.ds !== 'all') msg += ' in ' + DS_NAMES[state.ds];
    if (state.ds === 'all' && hasQ) { var bd = breakdown(res); if (bd) msg += ' (' + bd + ')'; }
    msg += '. Showing ' + fmt(shown) + '. Sorted by ' + (state.sort === 'amount' ? 'highest dollar amount' : state.sort === 'az' ? 'A–Z' : 'relevance') + '.';
    status.textContent = msg;
    syncUrl();
  }

  function syncUrl() {
    if (!history.replaceState) return;
    var p = [];
    if (state.q) p.push('q=' + encodeURIComponent(state.q));
    if (state.ds !== 'all') p.push('ds=' + state.ds);
    if (state.sort !== 'relevance') p.push('sort=' + state.sort);
    history.replaceState(null, '', location.pathname + (p.length ? '?' + p.join('&') : ''));
  }

  function readUrl() {
    var p = new URLSearchParams(location.search);
    state.q = (p.get('q') || '').trim();
    input.value = state.q;
    var ds = p.get('ds');
    state.ds = DS_NAMES[ds] && ds !== 'all' ? ds : 'all';
    var so = p.get('sort');
    state.sort = so === 'amount' || so === 'az' ? so : 'relevance';
    sortSel.value = state.sort;
  }

  function examples() {
    exList.innerHTML = EXAMPLES.map(function (e) {
      return '<li><button type="button" data-q="' + esc(e) + '">' + esc(e) + '</button></li>';
    }).join('');
    exList.addEventListener('click', function (ev) {
      var b = ev.target.closest('button[data-q]');
      if (!b) return;
      input.value = b.getAttribute('data-q');
      state.q = input.value;
      state.shown = PAGE;
      render();
      input.focus();
    });
  }

  function fillCoverage() {
    var rows = [
      ['medicare', 'Medicare DMEPOS', 'CMS 2024 Medicare Durable Medical Equipment, Prosthetics, Orthotics and Supplies suppliers in Arizona, from the <a href="/public-dollars.html">Public Dollars</a> dataset.'],
      ['grants', 'USASpending', 'Federal assistance awards to Arizona recipient addresses, FY2024–FY2025, from the <a href="/public-dollars.html?dataset=grants">Public Dollars</a> dataset.'],
      ['civic', 'Civic Watch', '<a href="/civic-watch.html">Civic Watch</a> dispatches (' + fmt(counts.civic_dispatches) + ') and <a href="/errors-and-questions.html">Errors and Questions</a> entries (' + fmt(counts.errors_questions) + ').'],
      ['ai', 'AI Legislation', 'Arizona state AI bills, federal AI bills tied to Arizona, Arizona legislators and members of Congress, and AI court cases, from <a href="/ai-legislation.html">AI Legislation</a>.'],
      ['projects', 'Projects', 'The Desert Sunlight Project tools (ZombieLaws.org, Dangerous Munitions Near Me and Buried Risk Reports) and the sections of this site.']
    ];
    coverage.innerHTML = rows.map(function (r) {
      return '<li><strong>' + r[1] + '</strong> (' + fmt(counts[r[0]]) + ' records): ' + r[2] + '</li>';
    }).join('') + '<li><strong>Total</strong>: ' + fmt(counts.all) + ' records.</li>';
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    state.q = input.value.trim();
    state.shown = PAGE;
    render();
  });
  input.addEventListener('input', function () {
    state.q = input.value.trim();
    state.shown = PAGE;
    render();
  });
  clearBtn.addEventListener('click', function () {
    input.value = '';
    state.q = '';
    state.shown = PAGE;
    render();
    input.focus();
  });
  pills.forEach(function (b) {
    b.addEventListener('click', function () {
      state.ds = b.getAttribute('data-ds');
      state.shown = PAGE;
      render();
    });
  });
  sortSel.addEventListener('change', function () {
    state.sort = sortSel.value;
    state.shown = PAGE;
    render();
  });
  more.addEventListener('click', function () {
    var before = state.shown;
    state.shown += PAGE;
    render();
    var items = list.querySelectorAll('.s-card h3 a');
    if (items[before]) items[before].focus();
  });

  examples();
  readUrl();
  fetch('/search/index.json').then(function (r) {
    if (!r.ok) throw new Error('HTTP ' + r.status);
    return r.json();
  }).then(function (d) {
    counts = d.counts;
    records = d.records;
    records.forEach(function (r) {
      r._k = fold(r.k + ' ' + r.t);
      r._t = fold(r.t);
      r._c = fold(r.c || '');
    });
    fillCoverage();
    render();
  }).catch(function (e) {
    status.textContent = 'The search index could not be loaded. Each section can still be browsed directly from the menu above.';
    console.error(e);
  });
})();
