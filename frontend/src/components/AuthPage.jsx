import { useState } from "react";
import { logIn, register } from "../api.js";
import Icon from "./Icon.jsx";
import ThemeButton from "./ThemeButton.jsx";

const FEATURES = [
  ["question", "Ask in plain English", "Get a short answer, a chart and the data behind it."],
  ["trend", "Forecast what comes next", "Three models are tested on your past data."],
  ["alert", "Find unusual records", "See what stands out, and why."],
  ["lock", "Your data stays separate", "Only your account can open the files you upload."],
];

/** The first page: log in, or create an account. */
export default function AuthPage({ info, onLoggedIn }) {
  const [mode, setMode] = useState("login");
  const isNew = mode === "register";
  return (
    <div className="auth">
      <section className="auth-about">
        <p className="brand">
          <Icon name="logo" size={24} /> InsightAgent
        </p>
        <h1>Answers from your data, without writing SQL</h1>
        <ul>
          {FEATURES.map(([icon, title, text]) => (
            <li key={title}>
              <Icon name={icon} size={20} />
              <div>
                <strong>{title}</strong>
                <p>{text}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>
      <main className="auth-form">
        <div className="auth-theme">
          <ThemeButton />
        </div>
        <div className="auth-box">
          <h2>{isNew ? "Create your account" : "Welcome back"}</h2>
          <p className="muted">
            {isNew
              ? "You start with a sample music store, and can add your own files."
              : "Log in to see your data and earlier questions."}
          </p>
          {/* The key empties the form when the mode changes. */}
          <AuthForm key={mode} isNew={isNew} info={info} onLoggedIn={onLoggedIn} />
          <p className="muted small">
            {isNew ? "Already have an account? " : "New here? "}
            <button className="link" onClick={() => setMode(isNew ? "login" : "register")}>
              {isNew ? "Log in" : "Create an account"}
            </button>
          </p>
          {info.demo && (
            <p className="muted small">
              This is a demo. Accounts and files are deleted from time to time, so do not
              upload private data.
            </p>
          )}
        </div>
      </main>
    </div>
  );
}

function AuthForm({ isNew, info, onLoggedIn }) {
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const [visible, setVisible] = useState(false);

  async function submit(event) {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.target));
    setBusy(true);
    setError(null);
    try {
      onLoggedIn(await (isNew ? register(form) : logIn(form)));
    } catch (problem) {
      setError(problem.message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit}>
      {isNew && (
        <Field label="Full name" name="name" autoComplete="name" maxLength={80} autoFocus />
      )}
      <Field
        label="Email"
        name="email"
        type="email"
        autoComplete="email"
        maxLength={200}
        autoFocus={!isNew}
      />
      <Field
        label="Password"
        hint={isNew ? "At least 8 characters" : undefined}
        name="password"
        type={visible ? "text" : "password"}
        autoComplete={isNew ? "new-password" : "current-password"}
        minLength={isNew ? 8 : undefined}
        maxLength={200}
      />
      <label className="checkbox small">
        <input
          type="checkbox"
          checked={visible}
          onChange={(event) => setVisible(event.target.checked)}
        />
        Show password
      </label>
      {isNew && info.needs_access_code && (
        <Field
          label="Access code"
          hint="You get it from the person who shared this app"
          name="access_code"
          type="password"
          autoComplete="off"
        />
      )}
      {error && (
        <p className="message error" role="alert">
          {error}
        </p>
      )}
      <button className="primary" type="submit" disabled={busy}>
        {busy ? "Please wait…" : isNew ? "Create account" : "Log in"}
      </button>
    </form>
  );
}

function Field({ label, hint, name, ...input }) {
  return (
    <div className="field">
      <label htmlFor={name}>{label}</label>
      <input id={name} name={name} required aria-describedby={hint && `${name}-hint`} {...input} />
      {hint && (
        <span id={`${name}-hint`} className="muted small">
          {hint}
        </span>
      )}
    </div>
  );
}
