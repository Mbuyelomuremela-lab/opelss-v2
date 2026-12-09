/* Staff inactivity timer.
 *
 * The server ends a session after PERMANENT_SESSION_LIFETIME without a request (30 min). This script mirrors that
 * on screen: a minute before, it asks "Are you still there?"; with no answer it goes to the login page.
 * The clock is the time of the last request to the server, shared between tabs through localStorage, so working in
 * one tab keeps the others alive too. Moving the mouse alone doesn't count, because it doesn't reach the server.
 */
(function () {
  const me = document.currentScript;
  const lifetime = parseInt(me.dataset.lifetime, 10) * 1000;
  const warnFor = parseInt(me.dataset.warn, 10) * 1000;
  const KEY = "opelss_last_server_activity";
  const modalEl = document.getElementById("idleModal");
  if (!lifetime || !modalEl || !window.bootstrap) return;

  const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
  const countdown = document.getElementById("idleCountdown");
  let shown = false;
  let leaving = false;

  function markActivity() {
    try { localStorage.setItem(KEY, String(Date.now())); } catch (e) { /* private mode: this tab only */ }
    lastLocal = Date.now();
  }
  let lastLocal = Date.now();
  function lastActivity() {
    let shared = 0;
    try { shared = parseInt(localStorage.getItem(KEY), 10) || 0; } catch (e) { /* ignore */ }
    return Math.max(shared, lastLocal);
  }

  function logout() {
    if (leaving) return;
    leaving = true;
    window.location.href = me.dataset.logout;
  }

  function tick() {
    const left = lifetime - (Date.now() - lastActivity());
    if (left <= 0) return logout();
    if (left <= warnFor) {
      countdown.textContent = Math.ceil(left / 1000);
      if (!shown) { shown = true; modal.show(); }
    } else if (shown) {
      shown = false;  // another tab was used: the session is fresh again
      modal.hide();
    }
  }

  document.getElementById("idleStay").addEventListener("click", function () {
    fetch(me.dataset.keepalive, {
      method: "POST", credentials: "same-origin",
      headers: { "X-CSRFToken": me.dataset.csrf, "X-Requested-With": "fetch" },
    }).then(function (res) {
      if (res.ok) { markActivity(); shown = false; modal.hide(); }
      else logout();  // the session had already ended
    }).catch(function () { logout(); });
  });

  markActivity();  // this page load was a request
  setInterval(tick, 1000);
  // a laptop waking from sleep: check straight away
  document.addEventListener("visibilitychange", function () { if (!document.hidden) tick(); });
})();
