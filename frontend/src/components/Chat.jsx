import { useEffect, useRef, useState } from "react";
import Answer from "./Answer.jsx";
import Icon from "./Icon.jsx";

const EXAMPLES = [
  {
    icon: "table",
    title: "Compare and rank",
    about: "Find your best customers, products or places.",
    question: "Which 5 customers spent the most?",
  },
  {
    icon: "question",
    title: "See totals over time",
    about: "Follow how a number changes by month or year.",
    question: "Show total sales for each year",
  },
  {
    icon: "trend",
    title: "Forecast the future",
    about: "Estimate the next days, weeks or months.",
    question: "Predict next month's sales",
  },
  {
    icon: "alert",
    title: "Find unusual records",
    about: "Spot entries that may be mistakes or special cases.",
    question: "Find unusual invoices",
  },
];

/** The questions and answers, with the question box below them. */
export default function Chat({ messages, waiting, onAsk }) {
  const lastMessage = useRef(null);

  // Bring each new question into view, and again when its answer arrives.
  useEffect(() => {
    lastMessage.current?.scrollIntoView({ block: "start" });
  }, [messages]);

  return (
    <main className="chat">
      <div className="messages" aria-live="polite">
        {messages.length === 0 && <Welcome onAsk={onAsk} />}
        {messages.map((message, index) => (
          <article
            key={message.id}
            ref={index === messages.length - 1 ? lastMessage : undefined}
          >
            <h2 className="question">{message.question}</h2>
            <Reply message={message} />
          </article>
        ))}
      </div>
      <QuestionBox disabled={waiting} onAsk={onAsk} />
    </main>
  );
}

function Welcome({ onAsk }) {
  return (
    <div className="welcome">
      <h1>What would you like to know?</h1>
      <p className="muted">
        Ask about your data in plain English. Start with an example from the sample music
        store, or upload your own CSV file.
      </p>
      <div className="examples">
        {EXAMPLES.map(({ icon, title, about, question }) => (
          <button key={title} onClick={() => onAsk(question)}>
            <Icon name={icon} size={20} />
            <strong>{title}</strong>
            <span className="muted small">{about}</span>
            <span className="example-question small">“{question}”</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function Reply({ message }) {
  if (message.answer) return <Answer answer={message.answer} />;
  if (message.error) {
    return (
      <div className="message error" role="alert">
        <strong>{message.blocked ? "Blocked for safety" : "No answer"}</strong>
        <p>{message.error}</p>
      </div>
    );
  }
  return (
    <p className="answer working muted">
      <span className="spinner" />
      Reading your data and preparing the answer. A forecast can take up to half a minute.
    </p>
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
      <button className="primary" type="submit" disabled={disabled || !text.trim()}>
        Ask
      </button>
    </form>
  );
}
