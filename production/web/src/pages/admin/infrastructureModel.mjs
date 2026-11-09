/** UI checks complement server-side validation; administrative API remains authoritative. */
export const PROTOCOLS = {
  vless_xhttp_tls: "VLESS · XHTTP · TLS",
  vless_reality: "VLESS · REALITY / Vision",
  amneziawg_3_1: "AmneziaWG 3.1",
};
export const SCOPES = { device: "Устройство", user: "Пользователь", group: "Группа", plan: "Тариф", global: "Все пользователи" };
export const CLIENTS = { android: "Android", ios: "iOS", openwrt: "OpenWrt / TeaVPN", third_party: "Сторонний клиент" };
export const list = value => Array.isArray(value) ? value : Array.isArray(value?.items) ? value.items : [];
export const ids = input => [...new Set(String(input || "").split(/[\s,;]+/).map(item => item.trim()).filter(Boolean))];
export const metric = (value, unit = "") => value === null || value === undefined || value === "" || typeof value === "boolean" || !Number.isFinite(Number(value)) ? "—" : `${new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format(Number(value))}${unit}`;
export const country = value => String(value || "").trim().toUpperCase();
export function validateCountry(value) {
  if (!/^[A-Z]{2}$/.test(country(value))) throw new Error("Укажите двухбуквенный код страны, например DE.");
  return country(value);
}
export function compatibleServers(servers, protocol, role) {
  return servers.filter(server => server.status !== "retired" && (!role || server.roles?.includes(role)) && (!protocol || server.protocols?.includes(protocol)));
}
export function validateRoute(form, servers, routes = []) {
  if (!form.name?.trim()) throw new Error("Укажите название маршрута.");
  validateCountry(form.exit_country);
  const entry = servers.find(item => item.id === form.entry_node_id), exit = servers.find(item => item.id === form.exit_node_id);
  if (!entry || !exit) throw new Error("Выберите входной и выходной серверы.");
  if (entry.status === "retired" || exit.status === "retired") throw new Error("Выведенный из эксплуатации сервер нельзя назначить маршруту.");
  if (!entry.protocols?.includes(form.entry_protocol)) throw new Error("Входной сервер не поддерживает выбранный протокол.");
  if (!entry.roles?.includes("entry")) throw new Error("Входному серверу нужна роль Entry.");
  if (country(form.exit_country) === "RU") throw new Error("Выход должен находиться за пределами России.");
  if (!exit.roles?.includes("exit")) throw new Error("Выходному серверу нужна роль Exit.");
  if (country(exit.country_code) !== country(form.exit_country)) throw new Error("Страна маршрута должна совпадать со страной выходного сервера.");
  if (form.kind === "direct") {
    if (entry.id !== exit.id) throw new Error("Для Direct вход и выход должны быть одним сервером.");
    if (form.transit_protocol) throw new Error("Прямому маршруту не нужен транзитный протокол.");
  } else if (form.kind === "ru_relay") {
    if (country(entry.country_code) !== "RU" || entry.id === exit.id || !entry.roles?.includes("relay")) throw new Error("RU Relay требует российский Entry / Relay и отдельный зарубежный Exit.");
    if (!form.transit_protocol  || !exit.protocols?.includes(form.transit_protocol)) throw new Error("Выходной сервер должен поддерживать зашифрованный транзитный протокол.");
    if (form.entry_protocol === "amneziawg_3_1" || form.transit_protocol === "amneziawg_3_1") throw new Error("Для AmneziaWG сейчас предусмотрен только Direct.");
  } else throw new Error("Неизвестный тип маршрута.");
  for (const fallbackId of form.fallback_route_ids || []) {
    const fallback = routes.find(item => item.id === fallbackId);
    if (!fallback || fallback.id === form.id || country(fallback.exit_country) !== country(form.exit_country) || ((fallback.entry_protocol === "amneziawg_3_1") !== (form.entry_protocol === "amneziawg_3_1"))) throw new Error("Резервный маршрут должен быть отдельным маршрутом в ту же страну.");
  }
  return { ...form, name: form.name.trim(), exit_country: country(form.exit_country) };
}
export function assignmentPayload(form) {
  const exit_country = validateCountry(form.exit_country);
  if (!Object.hasOwn(SCOPES, form.scope)) throw new Error("Выберите область назначения.");
  const target_ids = form.scope === "global" ? [] : ids(form.targets);
  if (form.scope !== "global" && !target_ids.length && !(form.scope === "device" && form.device_type)) throw new Error("Укажите хотя бы один ID назначения.");
  if (target_ids.length > 200) throw new Error("Одна операция поддерживает до 200 выбранных ID.");
  if (!form.route_id) throw new Error("Выберите маршрут.");
  return { selector: { scope: form.scope, target_ids, device_type: form.scope === "device" ? form.device_type || null : null }, exit_country, route_id: form.route_id, client_type: form.client_type || null };
}
export function redact(value, depth = 0) {
  if (depth > 8) return "…";
  if (Array.isArray(value)) return value.slice(0, 200).map(item => redact(item, depth + 1));
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, /password|passwd|token|secret|private|credential|config|uuid|subscription_url/i.test(key) ? "[скрыто]" : redact(item, depth + 1)]));
  return typeof value === "string" ? value.slice(0, 4000) : value;
}
export function infrastructureError(error) {
  const detail = error?.response?.data?.detail;
  if (error?.response?.status === 409 && !detail) return "Конфликт изменения. Обновите данные и проверьте состояние операции.";
  if (typeof detail === "string") return detail;
  if (detail?.message) return detail.message;
  if (Array.isArray(detail)) return detail.map(item => item.msg).join("; ");
  if (error?.code === "ECONNABORTED") return "Время ожидания истекло. Обновите журнал перед повторной отправкой.";
  return error?.message && error.message !== "Network Error" ? error.message : "Нет связи с API инфраструктуры.";
}

export function measurementFor(overview, scope, targetId) {
  return list(overview?.metrics?.measurements).filter(item => item.scope === scope && item.target_id === targetId).sort((a, b) => Date.parse(b.observed_at) - Date.parse(a.observed_at))[0] || null;
}
export function serverPayload(form) {
  for (const endpoint of list(form.endpoints)) if (endpoint.secret_ref && !/^vault:[A-Za-z0-9_-]{1,180}$/.test(endpoint.secret_ref)) throw new Error("Use a vault: encrypted secret reference.");
  const allowed = new Set(["protocol","host","port","server_name","path","xhttp_host","alpn","fingerprint","spider_x","awg_version","public_key","short_id","template_tag","secret_ref"]);
  return { name: form.name.trim(), country_code: validateCountry(form.country_code), region: form.region || "", provider: form.provider || "", asn: form.asn === "" || form.asn == null ? null : Number(form.asn), roles: form.roles, protocols: form.protocols, endpoints: list(form.endpoints).map(endpoint => Object.fromEntries(Object.entries(endpoint).filter(([key, value]) => allowed.has(key) && (key !== "template_tag" || value) && (key !== "secret_ref" || (value && /^vault:[A-Za-z0-9_-]{1,180}$/.test(value)))))), status: form.status, maintenance: form.maintenance, priority: Number(form.priority), fallback_server_ids: form.fallback_server_ids || [] };
}
