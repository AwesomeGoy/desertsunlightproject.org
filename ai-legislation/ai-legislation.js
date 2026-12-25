/* AI Legislation: search and filter the state and federal lists. Without this file every record is shown. */
(function () {
  function setup(prefix, listId, countId, noun) {
    var list = document.getElementById(listId);
    if (!list) return;
    var items = Array.prototype.slice.call(list.querySelectorAll('li.rec'));
    var search = document.getElementById(prefix + '-search');
    var selects = ['session', 'congress', 'year', 'status', 'rating', 'role']
      .map(function (k) { return [k, document.getElementById(prefix + '-' + k)]; })
      .filter(function (p) { return p[1]; });
    var count = document.getElementById(countId);
    function apply() {
      var q = (search && search.value || '').trim().toLowerCase();
      var shown = 0;
      items.forEach(function (li) {
        var ok = !q || (li.getAttribute('data-search') || '').indexOf(q) !== -1;
        selects.forEach(function (p) {
          var v = p[1].value;
          if (v && li.getAttribute('data-' + p[0]) !== v) ok = false;
        });
        li.hidden = !ok;
        if (ok) shown++;
      });
      if (count) count.textContent = 'Showing ' + shown + ' of ' + items.length + ' ' + noun + '.';
    }
    if (search) search.addEventListener('input', apply);
    selects.forEach(function (p) { p[1].addEventListener('change', apply); });
    /* A link to a hidden record clears the filters so the record can be seen. */
    window.addEventListener('hashchange', function () {
      var el = document.getElementById(decodeURIComponent(location.hash.slice(1)));
      if (el && el.classList.contains('rec') && el.hidden && list.contains(el)) {
        if (search) search.value = '';
        selects.forEach(function (p) { p[1].value = ''; });
        apply();
        var dd = el.querySelector('details');
        if (dd) dd.open = true;
        el.scrollIntoView();
      }
    });
  }
  setup('s', 's-list', 's-count', 'measures');
  setup('f', 'f-list', 'f-count', 'bills');
})();
