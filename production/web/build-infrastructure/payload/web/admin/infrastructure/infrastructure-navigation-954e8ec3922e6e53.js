// Additive, same-origin link for the retained live admin SPA. No account access.
(() => {
  "use strict";
  let scheduled = false;
  function update() {
    scheduled = false;
    if (!/^\/admin(?:\/|$)/.test(location.pathname) || /^\/admin\/login\/?$/.test(location.pathname)) return;
    document.querySelectorAll("nav").forEach(nav => {
      const reference = nav.querySelector('a[href="/admin/servers"]');
      if (!reference || nav.querySelector('[data-teavpn-infrastructure-nav],a[href="/admin/infrastructure"],a[href="/admin/infrastructure/"]')) return;
      const link = document.createElement("a");
      link.href = "/admin/infrastructure/";
      link.className = reference.className;
      link.dataset.teavpnInfrastructureNav = "true";
      link.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="8" y="2" width="8" height="6" rx="1"/><path d="M12 8v5M5 13h14M5 13v3m14-3v3"/><rect x="1" y="16" width="8" height="6" rx="1"/><rect x="15" y="16" width="8" height="6" rx="1"/></svg><span>VPN Infrastructure</span>';
      reference.after(link);
    });
  }
  function schedule() { if (!scheduled) { scheduled = true; queueMicrotask(update); } }
  new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true });
  addEventListener("popstate", schedule);
  update();
})();
