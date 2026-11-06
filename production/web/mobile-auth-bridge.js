/* Existing Telegram Mini App handoff. No app token, verifier or device code is stored here. */
(() => {
  "use strict";
  if (location.protocol !== "https:" || location.hostname !== "vpntea.store") return;
  const fromURL = new URLSearchParams(location.search).get("tgWebAppStartParam") ||
    new URLSearchParams(location.hash.slice(1)).get("tgWebAppStartParam");
  const pattern = /^mobile_(mra_[A-Za-z0-9_-]{24})$/;
  const start = () => {
    const app = window.Telegram?.WebApp;
    // Wait for the SDK before capturing its signed data in button callbacks.
    if (!app) return false;
    const value = app?.initDataUnsafe?.start_param || fromURL;
    if (!pattern.test(value || "")) return false;
    const requestID = value.match(pattern)[1];
    if (document.getElementById("teavpn-native-login")) return true;
    const host = document.createElement("div"); host.id = "teavpn-native-login";
    Object.assign(host.style, { position: "fixed", inset: "0", zIndex: "2147483647", background: "#101b22", color: "#edf8f4", display: "grid", placeItems: "center", padding: "24px", font: "16px system-ui" });
    const card = document.createElement("section"); card.style.maxWidth = "420px";
    const title = document.createElement("h1"); title.textContent = "Вход в TeaVPN на телефоне";
    const info = document.createElement("p"); info.textContent = "Проверяем запрос…";
    const code = document.createElement("p"); Object.assign(code.style, { fontSize: "30px", letterSpacing: "3px", fontWeight: "700" });
    const button = document.createElement("button"); button.textContent = "Подтвердить вход"; button.disabled = true;
    Object.assign(button.style, { padding: "16px 24px", background: "#71d2b0", border: "0", borderRadius: "12px", fontSize: "16px", cursor: "pointer" });
    const cancel = document.createElement("button"); cancel.textContent = "Отмена";
    Object.assign(cancel.style, { marginLeft: "16px", padding: "16px", borderRadius: "12px" });
    cancel.onclick = () => { host.remove(); app?.close(); };
    card.append(title, info, code, button, cancel); host.append(card); document.body.append(host);
    const base = "/api/mobile/v1/auth/telegram/";
    let request;
    fetch(base + "request/" + requestID, { cache: "no-store", credentials: "omit", redirect: "error" })
      .then(async response => { if (!response.ok) throw new Error(); return response.json(); })
      .then(value => {
        request = value;
        if (!/^[A-F0-9]{4}-[A-F0-9]{4}$/.test(value.user_code)) throw new Error();
        code.textContent = value.user_code;
        info.textContent = "Сравните этот код с кодом в приложении TeaVPN. Подтверждайте только свой запрос входа на «" + String(value.device_name).slice(0, 96) + "».";
        button.disabled = !app?.initData;
        if (!app?.initData) info.textContent = "Откройте эту страницу из приложения TeaVPN через Telegram. Подписанные данные Telegram не получены.";
      }).catch(() => { info.textContent = "Запрос истёк или недоступен. Начните вход заново в TeaVPN."; });
    button.onclick = async () => {
      if (!request || !app?.initData) return;
      button.disabled = true;
      try {
        const response = await fetch(base + "confirm", { method: "POST", credentials: "omit", cache: "no-store", redirect: "error",
          headers: { "Content-Type": "application/json" }, body: JSON.stringify({ request_id: requestID, init_data: app.initData, user_code: request.user_code, consent: true }) });
        if (!response.ok) throw new Error();
        info.textContent = "Вход подтверждён. Вернитесь в приложение TeaVPN.";
        button.textContent = "Готово";
      } catch { info.textContent = "Вход не подтверждён. Проверьте, что этот Telegram уже связан с вашим аккаунтом TeaVPN, и начните вход заново."; }
    };
    app?.ready(); return true;
  };
  let attempts = 0;
  const tick = () => { if (!document.body || !start()) { if (++attempts < 50) setTimeout(tick, 200); } };
  if (!window.Telegram?.WebApp && fromURL?.match(pattern)) {
    const sdk = document.createElement("script"); sdk.src = "https://telegram.org/js/telegram-web-app.js?64"; sdk.onload = tick; document.head.append(sdk);
  }
  tick();
})();
