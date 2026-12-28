import { useEffect, useRef, useState } from "react";
import { askQuestion } from "../api.js";
import ForecastResult from "./ForecastResult.jsx";
import ResultChart from "./ResultChart.jsx";
import ResultTable from "./ResultTable.jsx";

const EXAMPLES = [
  "Which 5 customers spent the most?",
  "Show total sales for each year",
  "What share of tracks does each media type have?",
  "Predict next month's sales",
  "Find unusual invoices",
];

/** The list of questions and answers, with the question box below it. */
export default function Chat() {
  // Each message: { id, question, answer?, error?, blocked? }
  const [messages, setMessages] = useState([]);
  const lastMessage = useRef(null);
  const waiting = messages.some((message) => !message.answer && !message.error);

  // Bring each new question into view, and again when its answer arrives.
  useEffect(() => {
    lastMessage.current?.scrollIntoView({ block: "start" });
  }, [messages]);

  async function ask(question) {
    const id = crypto.randomUUID();
    setMessages((old) => [...old, { id, question }]);
    const result = await askQuestion(question).then(
      (answer) => ({ answer }),
      (error) => ({ error: error.message, blocked: error.blocked }),
    );
    setMessages((old) =>
      old.map((message) => (message.id === id ? { ...message, ...result } : message)),
    );
  }

  return (
    <main className="chat">
      <div className="messages" aria-live="polite">
        {messages.length === 0 && (
          <div className="welcome">
            <h2>Ask a question about your data</h2>
            <p className="muted">
              Try one of these on the sample music store, or upload your own CSV file.
            </p>
            {EXAMPLES.map((example) => (
              <button key={example} className="example" onClick={() => ask(example)}>
                {example}
              </button>
            ))}
          </div>
        )}
        {messages.map((message, index) => (
          <article
            key={message.id}
            ref={index === messages.length - 1 ? lastMessage : undefined}
          >
            <h2 className="question">{message.question}</h2>
            {message.answer && <Answer answer={message.answer} />}
            {message.error && (
              <p className="error" role="alert">
                <strong>{message.blocked ? "Blocked for safety:" : "No answer:"}</strong>{" "}
                {message.error}
              </p>
            )}
            {!message.answer && !message.error && (
              <p className="muted">Working on it… A forecast can take up to half a minute.</p>
            )}
          </article>
        ))}
      </div>
      <QuestionBox disabled={waiting} onAsk={ask} />
    </main>
  );
}

function Answer({ answer }) {
  return (
    <div className="answer">
      <p className="summary">{answer.summary}</p>
      {answer.forecast ? (
        <ForecastResult rows={answer.rows} forecast={answer.forecast} />
      ) : (
        <ResultChart rows={answer.rows} chartType={answer.chart_type} />
      )}
      <ResultTable rows={answer.rows} truncated={answer.truncated} />
      {answer.notes.length > 0 && (
        <ul className="notes muted small" aria-label="Notes">
          {answer.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
      <details>
        <summary>
          Show SQL
          {answer.attempts > 1 && (
            <span className="muted"> (fixed itself, {answer.attempts} tries)</span>
          )}
        </summary>
        <pre>{answer.sql}</pre>
        <p className="muted tables-used">Tables used: {answer.tables_used.join(", ")}</p>
      </details>
      <TablesRead answer={answer} />
    </div>
  );
}

/** For large databases: which tables the search chose for the agent. */
function TablesRead({ answer }) {
  const { tables_read: read, tables_used: used, table_count: count } = answer;
  if (read.length >= count) return null;
  const usedNames = new Set(used.map((name) => name.toLowerCase()));
  return (
    <details>
      <summary>
        Show chosen tables{" "}
        <span className="muted">
          ({read.length} of {count})
        </span>
      </summary>
      <p className="muted small">
        The agent read only the tables that fit your question. If the wrong ones were
        chosen, write the name of the right table in your question.
      </p>
      <ul className="table-chips">
        {read.map((name) => {
          const isUsed = usedNames.has(name.toLowerCase());
          return (
            <li key={name} className={isUsed ? "used" : undefined}>
              {name}
              {isUsed && " (used)"}
            </li>
          );
        })}
      </ul>
    </details>
  );
}

function QuestionBox({ disabled, onAsk }) {
  const [text, setText] = useState("");

  function submit(event) {
    event.preventDefault();
    const question = text.trim();
    if (!question || disabled) return;
    setText("");
    onAsk(question);
  }

  return (
    <form className="question-box" onSubmit={submit}>
      <input
        value={text}
        onChange={(event) => setText(event.target.value)}
        placeholder="Ask a question about your data"
        aria-label="Your question"
        maxLength={1000}
      />
      <button type="submit" disabled={disabled || !text.trim()}>
        Ask
      </button>
    </form>
  );
}
