const BASE_URL = (import.meta.env.VITE_API_BASE_URL || "").replace(/\/+$/, "");

export function endpoint(path) {
  return `${BASE_URL}${path.startsWith("/") ? path : `/${path}`}`;
}

async function request(path, { apiKey, ...options } = {}) {
  const headers = new Headers(options.headers || {});
  if (apiKey) headers.set("Authorization", `Bearer ${apiKey}`);
  const response = await fetch(endpoint(path), { ...options, headers });
  const raw = await response.text();
  let data = null;
  try { data = raw ? JSON.parse(raw) : {}; }
  catch { data = { detail: raw || "The server returned an invalid response." }; }

  if (!response.ok) {
    const message = data?.detail || data?.message || `Request failed (${response.status})`;
    const error = new Error(typeof message === "string" ? message : JSON.stringify(message));
    error.status = response.status;
    throw error;
  }
  return data;
}

export function getHealth() {
  return fetch(endpoint("/health")).then(async (r) => {
    if (!r.ok) throw new Error(`Health check failed (${r.status})`);
    return r.json().catch(() => ({}));
  });
}

export function getDashboard(apiKey, signal) {
  return request("/api/observability/dashboard", { apiKey, signal });
}

export function createChatCompletion({ apiKey, model, messages, chaos, signal }) {
  const headers = { "Content-Type": "application/json" };
  if (chaos) headers["X-Tomato-Chaos"] = chaos;
  return request("/v1/chat/completions", {
    apiKey, signal, method: "POST", headers,
    body: JSON.stringify({ model, messages })
  });
}
