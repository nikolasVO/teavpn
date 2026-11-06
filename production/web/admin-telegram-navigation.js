// Add a Telegram entry to the preserved deployed admin SPA, including client routing.
(() => {
  "use strict";
  let scheduled = false;
  function update() {
    scheduled = false;
    if (!/^\/admin\/login\/?$/.test(location.pathname)) return;
    document.querySelectorAll('form').forEach(form => {
      if (!form.querySelector('input[type="password"]') || !form.querySelector('input[name="username"],input[data-testid="admin-username"]')) return;
      const parent = form.parentElement;
      if (parent.querySelector('[data-teavpn-admin-telegram]')) return;
      const link = document.createElement('a');
      link.href = '/admin/telegram/';
      link.dataset.teavpnAdminTelegram = 'true';
      link.textContent = 'Войти через Telegram';
      Object.assign(link.style, { display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '48px', marginTop: '24px', border: '1px solid currentColor', borderRadius: '10px', color: 'inherit', textDecoration: 'none', font: 'inherit' });
      form.after(link);
    });
  }
  function schedule() {
    if (!scheduled) { scheduled = true; queueMicrotask(update); }
  }
  new MutationObserver(schedule).observe(document.documentElement, { childList: true, subtree: true });
  addEventListener('popstate', schedule);
  update();
})();
