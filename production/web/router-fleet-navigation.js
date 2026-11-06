// Static link for the existing deployed SPA; no account data or API access.
// The source SPA also includes the fleet route and navigation for future builds.
(() => {
  let scheduled = false;
  function update() {
    scheduled = false;
    if (!/^\/admin(?:\/|$)/.test(location.pathname) || /^\/admin\/login\/?$/.test(location.pathname)) return;
    document.querySelectorAll('nav').forEach(nav => {
      const reference = nav.querySelector('a[href="/admin/servers"]');
      if (!reference || nav.querySelector('[data-teavpn-fleet-nav],a[href="/admin/routers"],a[href="/admin/routers/"]')) return;
      const link = document.createElement('a');
      link.href = '/admin/routers/';
      link.className = reference.className;
      link.dataset.teavpnFleetNav = 'true';
      link.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="13" width="18" height="8" rx="2"/><path d="M7 13V6m10 7V6M8.5 3.5a6 6 0 0 1 7 0M10.5 7a2.5 2.5 0 0 1 3 0"/><path d="M7 17h.01M11 17h.01"/></svg><span>Роутеры</span>';
      reference.after(link);
    });
  }
  function schedule() {
    if (!scheduled) { scheduled = true; queueMicrotask(update); }
  }
  new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true });
  addEventListener('popstate', schedule);
  update();
})();
