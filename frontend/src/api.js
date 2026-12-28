// All calls to the FastAPI backend.

// In the Docker image, the backend serves this page too, so the address is empty.
const API_URL = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000";

// Kept only until the browser tab is closed.
const PASSWORD_KEY = "insightagent-password";

export function savePassword(password) {
  if (password) sessionStorage.setItem(PASSWORD_KEY, password);
  else sessionStorage.removeItem(PASSWORD_KEY);
}

function passwordHeader() {
  const password = sessionStorage.getItem(PASSWORD_KEY);
  // Headers only allow simple characters, so others are sent as they are in a URL.
  return password ? { "X-App-Password": encodeURIComponent(password) } : {};
}

/** Call the backend and return its JSON, or throw an Error with a clear message. */
async function request(path, options = {}) {
  let response;
  try {
    const headers = { ...options.headers, ...passwordHeader() };
    response = await fetch(API_URL + path, { ...options, headers });
  } catch {
    throw new Error("Cannot reach the backend. Check that it is running.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    // Our own errors are text. FastAPI's input errors are a list.
    const message = typeof detail === "string" ? detail : detail?.[0]?.msg;
    const error = new Error(message ?? "Something went wrong on the server.");
    error.status = response.status;
    error.blocked = data?.blocked === true;
    throw error;
  }
  return data;
}

export const getInfo = () => request("/info");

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
