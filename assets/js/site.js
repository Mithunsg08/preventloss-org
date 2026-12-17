/* PreventLoss.org: small, dependency-free behaviour. Everything degrades to plain HTML without it. */
(function () {
  var d = document, root = d.documentElement;
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce) root.classList.add('reduce');

  // mobile menu
  var nav = d.querySelector('.nav'), toggle = d.querySelector('.nav__toggle');
  if (nav && toggle) {
    toggle.addEventListener('click', function () {
      var open = nav.classList.toggle('is-open'); toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
    });
    d.addEventListener('keydown', function (e) { if (e.key === 'Escape' && nav.classList.contains('is-open')) { nav.classList.remove('is-open'); toggle.setAttribute('aria-expanded', 'false'); toggle.focus(); } });
  }

  // hero enters once on load
  requestAnimationFrame(function () { requestAnimationFrame(function () { root.classList.add('is-in'); }); });

  // the one dealt moment: a statement turns to ink word by word as it crosses the middle of the screen
  var st = d.querySelector('.statement');
  if (st && !reduce) {
    var words = st.querySelectorAll('.w');
    var update = function () {
      var r = st.getBoundingClientRect(), vh = window.innerHeight || 800;
      var p = (vh * 0.82 - r.top) / (r.height + vh * 0.36);          // 0 when it enters, 1 when it has crossed
      p = Math.max(0, Math.min(1, p));
      var n = Math.round(p * words.length);
      for (var i = 0; i < words.length; i++) words[i].classList.toggle('on', i < n);
    };
    var tick = false;
    window.addEventListener('scroll', function () { if (!tick) { tick = true; requestAnimationFrame(function () { update(); tick = false; }); } }, { passive: true });
    window.addEventListener('resize', update); update();
  } else if (st) { st.querySelectorAll('.w').forEach(function (w) { w.classList.add('on'); }); }

  // reading progress and table-of-contents highlight
  var bar = d.querySelector('.progress'), body = d.querySelector('.prose');
  if (bar && body) {
    var setBar = function () {
      var r = body.getBoundingClientRect(), vh = window.innerHeight;
      var total = r.height - vh * 0.4, done = Math.min(Math.max(-r.top + vh * 0.2, 0), Math.max(total, 1));
      bar.style.transform = 'scaleX(' + (done / Math.max(total, 1)).toFixed(4) + ')';
    };
    window.addEventListener('scroll', setBar, { passive: true }); window.addEventListener('resize', setBar); setBar();
  }
  var tocLinks = d.querySelectorAll('.toc a');
  if (tocLinks.length && 'IntersectionObserver' in window) {
    var map = {}; tocLinks.forEach(function (a) { map[a.getAttribute('href').slice(1)] = a; });
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { if (en.isIntersecting) { tocLinks.forEach(function (a) { a.classList.remove('is-active'); }); var a = map[en.target.id]; if (a) a.classList.add('is-active'); } });
    }, { rootMargin: '-20% 0px -70% 0px' });
    Object.keys(map).forEach(function (id) { var el = d.getElementById(id); if (el) io.observe(el); });
  }

  // articles page: topic chips and search (the list itself is plain, crawlable HTML)
  var list = d.querySelector('[data-article-list]');
  if (list) {
    var rows = [].slice.call(list.querySelectorAll('[data-cat]')), chips = [].slice.call(d.querySelectorAll('[data-filter]'));
    var q = d.querySelector('.search'), empty = d.querySelector('.empty'), cat = 'all';
    var apply = function () {
      var term = q ? q.value.trim().toLowerCase() : '', shown = 0;
      rows.forEach(function (r) {
        var ok = (cat === 'all' || r.dataset.cat === cat) && (!term || r.dataset.title.indexOf(term) !== -1);
        r.hidden = !ok; if (ok) shown++;
      });
      if (empty) empty.hidden = shown !== 0;
      chips.forEach(function (c) { c.setAttribute('aria-current', c.dataset.filter === cat ? 'true' : 'false'); });
    };
    chips.forEach(function (c) { c.addEventListener('click', function (e) { e.preventDefault(); cat = c.dataset.filter; apply(); if (history.replaceState) history.replaceState(null, '', cat === 'all' ? location.pathname : '?cat=' + cat); }); });
    if (q) q.addEventListener('input', apply);
    var want = new URLSearchParams(location.search).get('cat'); if (want) { cat = want.toLowerCase(); }
    apply();
  }
})();
