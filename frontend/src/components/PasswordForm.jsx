import { useState } from "react";
import { getInfo, savePassword } from "../api.js";

/** Asks for the password when the app is protected. */
export default function PasswordForm({ onSuccess }) {
  const [text, setText] = useState("");
  const [status, setStatus] = useState(null); // "busy" or an error message

  async function submit(event) {
    event.preventDefault();
    setStatus("busy");
    savePassword(text);
    try {
      onSuccess(await getInfo());
    } catch (error) {
      savePassword("");
      setStatus(error.status === 401 ? "This password is not correct." : error.message);
    }
  }

  return (
    <main className="password">
      <form onSubmit={submit}>
        <h1>InsightAgent</h1>
        <label htmlFor="password">Password</label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          autoFocus
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button type="submit" disabled={!text || status === "busy"}>
          Open
        </button>
        {status && status !== "busy" && (
          <p className="error small" role="alert">
            {status}
          </p>
        )}
      </form>
    </main>
  );
}
