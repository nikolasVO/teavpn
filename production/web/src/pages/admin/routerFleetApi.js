import axios from "axios";

export function fleetError(error) {
  const detail = error?.response?.data?.detail ?? error?.response?.data?.error;
  if (typeof detail === "string") return detail;
  if (detail && typeof detail.message === "string") return detail.message;
  if (Array.isArray(detail)) return detail.map(item => item.msg).filter(Boolean).join("; ") || "Проверьте введённые данные.";
  if (error?.code === "ECONNABORTED") return "Сервер не ответил вовремя. Перед повторной отправкой проверьте очередь операций.";
  return error?.message === "Network Error" ? "Нет связи с сервером. Проверьте подключение и обновите данные." : "Не удалось выполнить запрос. Повторите попытку.";
}

export function createFleetApi(base, adminToken) {
  const request = async (path, method = "GET", data, signal) => {
    if (!adminToken) throw new Error("Требуется вход администратора.");
    const response = await axios.request({
      url: `${base}/admin/routers${path}`, method, data, signal, timeout: 20000,
      headers: { Authorization: `Bearer ${adminToken}`, Accept: "application/json", "Cache-Control": "no-store" },
    });
    return response.data;
  };
  return {
    routers: signal => request("", "GET", undefined, signal),
    stations: signal => request("/stations", "GET", undefined, signal),
    jobs: signal => request("/jobs", "GET", undefined, signal),
    audit: signal => request("/audit", "GET", undefined, signal),
    detail: id => request(`/${encodeURIComponent(id)}`),
    openSupport: (id, values) => request(`/${encodeURIComponent(id)}/support`, "POST", values),
    supportSessions: id => request(`/${encodeURIComponent(id)}/support`),
    supportSession: (id, session) => request(`/${encodeURIComponent(id)}/support/${encodeURIComponent(session)}`),
    closeSupport: (id, session) => request(`/${encodeURIComponent(id)}/support/${encodeURIComponent(session)}`, "DELETE"),
    supportCommand: (id, session, values) => request(`/${encodeURIComponent(id)}/support/${encodeURIComponent(session)}/commands`, "POST", values),
    bulk: routers => request("/bulk", "POST", { routers }),
    update: (id, patch) => request(`/${encodeURIComponent(id)}`, "PATCH", patch),
    enrollment: values => request("/enrollments", "POST", values),
    job: values => request("/jobs", "POST", values),
    otaReleases: signal => request("/ota/releases", "GET", undefined, signal),
    otaRegister: release_id => request("/ota/releases", "POST", { release_id }),
    otaCampaigns: signal => request("/ota/campaigns", "GET", undefined, signal),
    otaCreateCampaign: values => request("/ota/campaigns", "POST", values),
    otaPause: id => request(`/ota/campaigns/${encodeURIComponent(id)}/pause`, "POST", {}),
  };
}

/** A small RFC4180 reader: quoted commas, quotes and newlines are supported. */
export function parseRouterCsv(input) {
  if (input.length > 120000) throw new Error("CSV слишком большой. Добавляйте не более 100 устройств за раз.");
  const rows = []; let row = [], field = "", quoted = false, afterQuote = false;
  const source = input.replace(/^\uFEFF/, "");
  for (let index = 0; index < source.length; index++) {
    const char = source[index];
    if (!quoted && afterQuote && char !== "," && char !== "\n" && char !== "\r" && char.trim() !== "") throw new Error("После закрывающей кавычки ожидается запятая или новая строка.");
    if (char === '"') {
      if (quoted && source[index + 1] === '"') { field += '"'; index++; }
      else if (quoted) { quoted = false; afterQuote = true; }
      else if (!afterQuote && field === "") quoted = true;
      else throw new Error("Проверьте кавычки в CSV.");
    } else if (!quoted && char === ",") { row.push(field.trim()); field = ""; afterQuote = false; }
    else if (!quoted && (char === "\n" || char === "\r")) {
      if (char === "\r" && source[index + 1] === "\n") index++;
      row.push(field.trim()); if (row.some(Boolean)) rows.push(row); row = []; field = ""; afterQuote = false;
    } else field += char;
  }
  if (quoted) throw new Error("В CSV не закрыты кавычки.");
  row.push(field.trim()); if (row.some(Boolean)) rows.push(row);
  if (rows.length < 2) throw new Error("Вставьте заголовок CSV и хотя бы одну строку устройства.");
  const header = rows.shift().map(value => value.toLowerCase());
  const allowed = ["asset_tag", "serial", "mac", "model", "batch", "client_email", "notes"];
  if (!header.includes("asset_tag") || new Set(header).size !== header.length || header.some(value => !allowed.includes(value))) throw new Error(`Нужен столбец asset_tag. Допустимые столбцы: ${allowed.join(", ")}.`);
  if (rows.length > 100) throw new Error("За один раз можно добавить не больше 100 роутеров.");
  const seen = new Set();
  return rows.map((values, index) => {
    if (values.length !== header.length) throw new Error(`Строка ${index + 2}: число значений не совпадает с заголовком.`);
    const item = Object.fromEntries(header.map((name, column) => [name, values[column]]).filter(([, value]) => value !== ""));
    item.model ||= "xiaomi-rd23";
    validateRouter(item, `Строка ${index + 2}: `);
    if (seen.has(item.asset_tag.toLowerCase())) throw new Error(`Повторяется инвентарный номер ${item.asset_tag}.`);
    seen.add(item.asset_tag.toLowerCase());
    return item;
  });
}

export function validateRouter(item, prefix = "") {
  if (!item.asset_tag?.trim() || item.asset_tag.length > 80 || /[\u0000-\u001f\u007f]/.test(item.asset_tag)) throw new Error(`${prefix}укажите инвентарный номер длиной до 80 символов.`);
  if (item.model !== "xiaomi-rd23") throw new Error(`${prefix}сейчас поддерживается только модель xiaomi-rd23.`);
  if (item.mac && !/^(?:[a-f\d]{2}:){5}[a-f\d]{2}$/i.test(item.mac)) throw new Error(`${prefix}MAC-адрес должен выглядеть как AA:BB:CC:DD:EE:FF.`);
  if (item.client_email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(item.client_email)) throw new Error(`${prefix}проверьте email клиента.`);
  if (item.serial && item.serial.length > 128) throw new Error(`${prefix}серийный номер слишком длинный.`);
  if (item.batch && item.batch.length > 80) throw new Error(`${prefix}название партии слишком длинное.`);
  if (item.notes && item.notes.length > 2000) throw new Error(`${prefix}заметка должна быть короче 2000 символов.`);
}

export function safeResult(value, depth = 0) {
  if (depth > 6) return "…";
  if (Array.isArray(value)) return value.slice(0, 100).map(item => safeResult(item, depth + 1));
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).slice(0, 100).map(([key, item]) => [key, /password|passwd|token|secret|private|enrollment_code|credential/i.test(key) ? "[скрыто]" : safeResult(item, depth + 1)]));
  return typeof value === "string" ? value.slice(0, 12000) : value;
}

export function validateStationManifest(value, origin) {
  if (!value || !/^[a-f\d]{64}$/.test(value.sha256) || !Number.isSafeInteger(value.size) || value.size < 1 || value.size > 50 * 1024 * 1024) throw new Error("Invalid station package manifest");
  const url = new URL(value.url, origin);
  if (url.origin !== origin || url.username || url.password || url.search || url.hash || !/^\/router-tools\/teavpn-station-[a-f\d]{16}\.zip$/.test(url.pathname)) throw new Error("Invalid station package URL");
  if (value.filename !== url.pathname.split("/").at(-1) || !value.filename.includes(value.sha256.slice(0, 16)) || !Array.isArray(value.platforms) || !["macos", "windows"].every(platform => value.platforms.includes(platform))) throw new Error("Station package identity mismatch");
  return { url: url.pathname, filename: value.filename, sha256: value.sha256, size: value.size };
}
