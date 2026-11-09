import axios from "axios";

export function createInfrastructureApi(base, token) {
  async function request(path, method = "GET", data, signal) {
    if (!token) throw new Error("Требуется вход администратора.");
    const response = await axios.request({ url: `${base}/admin/vpn-infrastructure${path}`, method, data, signal, timeout: 20000, headers: { Authorization: `Bearer ${token}`, Accept: "application/json", "Cache-Control": "no-store" } });
    return response.data;
  }
  return {
    get: (path, signal) => request(path, "GET", undefined, signal),
    async all(collection, signal) {
      const items = []; let total = 0;
      do {
        const page = await request(`/${collection}?limit=200&offset=${items.length}`, "GET", undefined, signal);
        const next = Array.isArray(page) ? page : page.items || [];
        items.push(...next); total = page.total ?? items.length;
        if (!next.length) break;
        if (items.length > 20000) throw new Error("Реестр слишком велик. Уточните фильтр на сервере.");
      } while (items.length < total);
      return items;
    },
    save: (collection, values, existing) => existing ? request(`/${collection}/${encodeURIComponent(existing.id)}?expected_revision=${encodeURIComponent(existing.revision)}`, "PUT", values) : request(`/${collection}`, "POST", values),
    preview: values => request("/assignments/preview", "POST", values),
    apply: preview_id => request("/assignments/apply", "POST", { preview_id }),
    rollback: audit_id => request("/assignments/rollback", "POST", { audit_id }),
    removeAssignment: item => request(`/assignments/${encodeURIComponent(item.id)}?expected_revision=${encodeURIComponent(item.revision)}`, "DELETE"),
    post: (path, values) => request(path, "POST", values),
  };
}
