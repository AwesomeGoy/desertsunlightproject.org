/* Desert Sunlight Project: small progressive enhancements. Pages read fine without this file. */
(function () {
  var root = document.documentElement;
  root.classList.add('js');
  var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  /* Back to top: appears after scrolling down */
  var top = document.querySelector('.to-top');
  if (top) {
    var toggle = function () { top.classList.toggle('show', window.scrollY > 400); };
    window.addEventListener('scroll', toggle, { passive: true });
    toggle();
    top.addEventListener('click', function (e) {
      e.preventDefault();
      window.scrollTo({ top: 0, behavior: reduce ? 'auto' : 'smooth' });
      var t = document.getElementById('top');
      if (t) { t.setAttribute('tabindex', '-1'); t.focus({ preventScroll: true }); }
      if (history.replaceState) history.replaceState(null, '', location.pathname + location.search);
    });
  }

  /* Civic Watch: filter chips by body */
  var filters = document.querySelector('.filters');
  if (filters) {
    filters.hidden = false;
    var buttons = filters.querySelectorAll('button[data-filter]');
    var apply = function (key) {
      buttons.forEach(function (b) { b.setAttribute('aria-pressed', String(b.getAttribute('data-filter') === key)); });
      document.querySelectorAll('.body-sec').forEach(function (sec) {
        sec.hidden = !(key === 'all' || sec.getAttribute('data-body') === key);
      });
      document.querySelectorAll('.month').forEach(function (m) {
        var any = Array.prototype.some.call(m.querySelectorAll('.body-sec'), function (s) { return !s.hidden; });
        m.hidden = !any;
      });
      document.querySelectorAll('.jump [data-body]').forEach(function (li) {
        li.hidden = !(key === 'all' || li.getAttribute('data-body') === key);
      });
    };
    buttons.forEach(function (b) { b.addEventListener('click', function () { apply(b.getAttribute('data-filter')); }); });
  }

  /* Open a collapsed dispatch (or archived month) when its link is followed */
  var openTarget = function () {
    var id = decodeURIComponent(location.hash.slice(1));
    if (!id) return;
    var el = document.getElementById(id);
    if (!el) return;
    var d = el.matches('details') ? el : el.querySelector('details');
    if (d) d.open = true;
    for (var p = el.parentElement; p; p = p.parentElement) {
      if (p.tagName === 'DETAILS') p.open = true;
      if (p.hidden) p.hidden = false;
    }
    el.scrollIntoView();
  };
  window.addEventListener('hashchange', openTarget);
  openTarget();
})();
