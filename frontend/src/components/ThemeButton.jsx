import { useEffect, useState } from "react";
import Icon from "./Icon.jsx";

/** Switches between light and dark mode, and remembers the choice. */
export default function ThemeButton() {
  // index.html has already set the first value: the saved one, or that of the system.
  const [theme, setTheme] = useState(document.documentElement.dataset.theme);
  const other = theme === "dark" ? "light" : "dark";

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
  }, [theme]);

  function change() {
    setTheme(other);
    try {
      localStorage.setItem("insightagent-theme", JSON.stringify(other));
    } catch {
      // Not remembered in some private windows
    }
  }

  return (
    <button
      className="icon-button"
      onClick={change}
      aria-label={`Switch to ${other} mode`}
      title={`Switch to ${other} mode`}
    >
      <Icon name={theme === "dark" ? "sun" : "moon"} />
    </button>
  );
}
