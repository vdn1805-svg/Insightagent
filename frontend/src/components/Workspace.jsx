import { useCallback, useEffect, useState } from "react";
import {
  askQuestion,
  deleteHistoryItem,
  getHistory,
  getHistoryItem,
  getTables,
} from "../api.js";
import { useSetting } from "../useSetting.js";
import Chat from "./Chat.jsx";
import DataPanel from "./DataPanel.jsx";
import HistoryList from "./HistoryList.jsx";
import Icon from "./Icon.jsx";
import ThemeButton from "./ThemeButton.jsx";
import UploadBox from "./UploadBox.jsx";

const isWide = () => window.matchMedia("(min-width: 1101px)").matches;

/** The app after the login: uploads and history, chat, and the data panel. */
export default function Workspace({ info, user, onLogOut }) {
  const [tables, setTables] = useState([]);
  const [history, setHistory] = useState([]);
  // Each message: { id, question, answer?, error?, blocked?, historyId? }
  const [messages, setMessages] = useState([]);
  const [openTable, setOpenTable] = useState(null);
  const [uploads, setUploads] = useState(0);
  const [error, setError] = useState(null);
  const [showMenu, setShowMenu] = useState(false); // only matters on phones
  const [savedShowData, setShowData] = useSetting("show-data", null);
  const [wasWide] = useState(isWide);
  const showData = savedShowData ?? wasWide;
  const waiting = messages.some((message) => !message.answer && !message.error);

  /** Run something that can fail, and show the problem at the top of the page. */
  const attempt = useCallback(async (action) => {
    try {
      await action();
      setError(null);
    } catch (problem) {
      setError(problem.message);
    }
  }, []);

  const loadHistory = useCallback(async () => setHistory(await getHistory()), []);
  const loadTables = useCallback(async () => setTables(await getTables()), []);
  const loadAll = useCallback(
    () => attempt(() => Promise.all([loadTables(), loadHistory()])),
    [attempt, loadTables, loadHistory],
  );

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  async function ask(question) {
    const id = crypto.randomUUID();
    setShowMenu(false);
    setMessages((old) => [...old, { id, question }]);
    const result = await askQuestion(question).then(
      (answer) => ({ answer, historyId: answer.history_id }),
      (problem) => ({ error: problem.message, blocked: problem.blocked }),
    );
    setMessages((old) =>
      old.map((message) => (message.id === id ? { ...message, ...result } : message)),
    );
    attempt(loadHistory);
  }

  function showTable(name) {
    setOpenTable(name);
    setShowData(true);
    setShowMenu(false);
  }

  const openItem = (item) =>
    attempt(async () => {
      const { detail } = await getHistoryItem(item.id);
      if (item.kind === "upload") {
        showTable(detail.table);
        return;
      }
      const result = detail.error ? detail : { answer: detail };
      const message = {
        id: crypto.randomUUID(),
        question: item.title,
        historyId: item.id,
        ...result,
      };
      // Keep a question on the page that still waits for its answer.
      setMessages((old) => [...old.filter((one) => !one.answer && !one.error), message]);
      setShowMenu(false);
    });

  const deleteItem = (item) =>
    attempt(async () => {
      await deleteHistoryItem(item.id);
      await loadHistory();
    });

  async function handleUploaded(table) {
    await loadAll();
    setUploads((number) => number + 1);
    showTable(table);
  }

  return (
    <div className={showData ? "workspace with-data" : "workspace"}>
      <header className="topbar">
        <button
          className="icon-button menu-button"
          onClick={() => setShowMenu(!showMenu)}
          aria-expanded={showMenu}
          aria-label="Uploads and history"
        >
          <Icon name="menu" />
        </button>
        <p className="brand">
          <Icon name="logo" size={22} /> InsightAgent
        </p>
        <button
          className="toolbar-button"
          aria-expanded={showData}
          aria-controls="data-panel"
          aria-label={showData ? "Hide data" : "Show data"}
          onClick={() => setShowData(!showData)}
        >
          <Icon name="table" /> <span>{showData ? "Hide data" : "Show data"}</span>
        </button>
        <ThemeButton />
        <div className="account">
          <span className="avatar" aria-hidden="true">
            {user.name[0].toUpperCase()}
          </span>
          <span className="account-name" title={user.email}>
            {user.name}
          </span>
          <button className="icon-button" onClick={onLogOut} aria-label="Log out" title="Log out">
            <Icon name="logout" />
          </button>
        </div>
      </header>
      <aside className={showMenu ? "sidebar shown" : "sidebar"} aria-label="Uploads and history">
        <UploadBox onUploaded={handleUploaded} maxMegabytes={info.max_upload_mb} />
        {info.demo && (
          <p className="muted small">
            This is a demo. Accounts and files are deleted from time to time, so do not
            upload private data.
          </p>
        )}
        <button
          className="new-question"
          disabled={waiting || messages.length === 0}
          onClick={() => {
            setMessages([]);
            setShowMenu(false);
          }}
        >
          <Icon name="plus" /> New question
        </button>
        <HistoryList
          items={history}
          activeId={messages.at(-1)?.historyId}
          onOpen={openItem}
          onDelete={deleteItem}
        />
      </aside>
      <div className="center">
        {error && (
          <div className="message error page-error" role="alert">
            <span>{error}</span>
            <button className="link" onClick={loadAll}>
              Try again
            </button>
          </div>
        )}
        <Chat messages={messages} waiting={waiting} onAsk={ask} />
      </div>
      {showData && (
        // A new key after each upload makes the open summary load again.
        <DataPanel
          key={uploads}
          tables={tables}
          openTable={openTable}
          onToggle={setOpenTable}
          onClose={() => setShowData(false)}
        />
      )}
    </div>
  );
}
