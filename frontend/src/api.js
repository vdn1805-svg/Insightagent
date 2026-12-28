// All calls to the FastAPI backend.

/** Call the backend and return its JSON, or throw an Error with a clear message. */
async function request(path, options) {
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("Cannot reach the backend. Check that it is running.");
  }
  if (response.status === 204) return null;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    // Our own errors are text. FastAPI's input errors are a list.
    const message = typeof detail === "string" ? detail : detail?.[0]?.msg;
    // During development, Vite answers with an empty error if the backend is off.
    const fallback = "The backend does not answer. Check that it is running.";
    const error = new Error(message ?? fallback);
    error.blocked = data?.blocked === true;
    if (response.status === 401) window.dispatchEvent(new Event("login-needed"));
    throw error;
  }
  return data;
}

const sendJson = (path, body) =>
  request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });

export const getInfo = () => request("/info");
export const register = (form) => sendJson("/auth/register", form);
export const logIn = (form) => sendJson("/auth/login", form);
export const logOut = () => request("/auth/logout", { method: "POST" });

export const getTables = () => request("/tables");
export const getEda = (table) => request(`/eda/${encodeURIComponent(table)}`);

export const getHistory = () => request("/history");
export const getHistoryItem = (id) => request(`/history/${id}`);
export const deleteHistoryItem = (id) => request(`/history/${id}`, { method: "DELETE" });

export const askQuestion = (question) => sendJson("/ask", { question });

export function uploadCsv(file) {
  const body = new FormData();
  body.append("file", file);
  return request("/upload", { method: "POST", body });
}
