import { useState } from "react";
import { formatDay } from "../format.js";
import Icon from "./Icon.jsx";

const TABS = {
  question: {
    title: "Questions",
    icon: "question",
    empty: "Your questions will appear here. Open one to see its answer again.",
  },
  upload: {
    title: "Files",
    icon: "file",
    empty: "Files you upload will appear here. Open one to see what is inside.",
  },
};

/** Earlier questions and uploads, grouped by day. */
export default function HistoryList({ items, activeId, onOpen, onDelete }) {
  const [kind, setKind] = useState("question");
  const shown = items.filter((item) => item.kind === kind);
  return (
    <section className="history">
      <h2>History</h2>
      <div className="tabs" role="group" aria-label="Kind of history">
        {Object.entries(TABS).map(([name, tab]) => (
          <button key={name} aria-pressed={kind === name} onClick={() => setKind(name)}>
            {tab.title}
          </button>
        ))}
      </div>
      {shown.length === 0 && <p className="muted small">{TABS[kind].empty}</p>}
      <ul>
        {shown.map((item, index) => {
          const day = formatDay(item.created_at);
          const isNewDay = index === 0 || day !== formatDay(shown[index - 1].created_at);
          return (
            <li key={item.id}>
              {isNewDay && <h3 className="muted">{day}</h3>}
              <div className={item.id === activeId ? "history-item active" : "history-item"}>
                <button className="history-open" title={item.title} onClick={() => onOpen(item)}>
                  <Icon name={TABS[kind].icon} size={16} />
                  <span>{item.title}</span>
                </button>
                <button
                  className="icon-button delete"
                  aria-label={`Remove "${item.title}" from the history`}
                  title="Remove from history"
                  onClick={() => onDelete(item)}
                >
                  <Icon name="close" size={14} />
                </button>
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
