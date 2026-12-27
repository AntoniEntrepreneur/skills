// "Approve all remaining" with one flag saved without a timestamp (B, seeded) and one just set (C).
// Approvals first come from a cache. While the bulk run is going: unpick A, and flag J before its turn.
setTimeout(function () {
  var rows = document.querySelectorAll('.row[data-row]'), log = {};
  var A = rows[0], B = rows[1], C = rows[2], J = rows[7];
  var all = document.getElementById('approve-all');
  var flag = function (r) { return r.querySelector('[data-flag]'); };
  var ids = function (c) { return Object.keys(window.__store[c]); };
  var places = function (c) { return [].map.call(rows, function (r, i) { return r.dataset.row in window.__store[c] ? i : -1; }).filter(function (i) { return i >= 0; }); };
  setTimeout(function () { log.disabledOnCache = all.disabled; }, 100);
  setTimeout(function () {
    log.legacy = { button: flag(B).textContent, note: B.querySelector('[data-note]').value };
    flag(C).click();
  }, 1200);
  setTimeout(function () { all.click(); log.armed = all.textContent; log.approvedWhileArmed = ids('approvals').length; }, 2000);
  setTimeout(function () {
    all.click();
    A.querySelector('[data-pick]').click();
    flag(J).click();
  }, 2100);
  setTimeout(function () {
    log.approved = places('approvals');
    log.flagged = places('flags');
    log.versions = ids('approvals').map(function (id) { return window.__store.approvals[id].version; });
    log.flagAt = (window.__store.flags[C.dataset.row] || {}).at;
    log.counts = ['s-done', 's-flag', 's-left'].map(function (i) { return document.getElementById(i).textContent; });
    log.unpickedLeft = !all.disabled;
    A.querySelector('[data-pick]').click();
    setTimeout(function () {
      log.after = { label: all.textContent, disabled: all.disabled };
      log.overlaps = window.__overlaps;
      var p = document.createElement('pre'); p.id = 'result'; p.textContent = JSON.stringify(log); document.body.appendChild(p);
    }, 800);
  }, 4000);
}, 300);
