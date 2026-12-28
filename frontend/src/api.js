// All calls to the FastAPI backend.

const API_URL = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

/** Call the backend and return its JSON, or throw an Error with a clear message. */
async function request(path, options) {
  let response;
  try {
    response = await fetch(API_URL + path, options);
  } catch {
    throw new Error("Cannot reach the backend. Check that it is running.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    // Our own errors are text. FastAPI's input errors are a list.
    const message = typeof detail === "string" ? detail : detail?.[0]?.msg;
    const error = new Error(message ?? "Something went wrong on the server.");
    error.blocked = data?.blocked === true;
    throw error;
  }
  return data;
}

export const getTables = () => request("/tables");

export const getEda = (table) => request(`/eda/${encodeURIComponent(table)}`);

export function uploadCsv(file) {
  const body = new FormData();
  body.append("file", file);
  return request("/upload", { method: "POST", body });
}

export const askQuestion = (question) =>
  request("/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question }),
  });
