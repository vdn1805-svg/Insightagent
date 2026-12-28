import { useCallback, useEffect, useState } from "react";
import { getInfo, logOut } from "./api.js";
import AuthPage from "./components/AuthPage.jsx";
import Workspace from "./components/Workspace.jsx";

/** Shows the login page, or the app if someone is logged in. */
export default function App() {
  const [info, setInfo] = useState(null);
  const [user, setUser] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    setError(null);
    getInfo().then(
      (data) => {
        setInfo(data);
        setUser(data.user);
      },
      (problem) => setError(problem.message),
    );
  }, []);

  useEffect(load, [load]);

  // A login ends after 30 days. Then any request can be the first to notice it.
  useEffect(() => {
    const showLogin = () => setUser(null);
    window.addEventListener("login-needed", showLogin);
    return () => window.removeEventListener("login-needed", showLogin);
  }, []);

  if (error) {
    return (
      <main className="start-error" role="alert">
        <p className="error">{error}</p>
        <button className="primary" onClick={load}>
          Try again
        </button>
      </main>
    );
  }
  if (!info) return null;
  if (!user) return <AuthPage info={info} onLoggedIn={setUser} />;
  return (
    <Workspace
      key={user.id} // another person never sees what the last one had open
      info={info}
      user={user}
      onLogOut={() => logOut().then(() => setUser(null), (e) => setError(e.message))}
    />
  );
}
