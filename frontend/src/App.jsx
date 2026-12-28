import { useCallback, useEffect, useState } from "react";
import { getInfo, getTables } from "./api.js";
import Chat from "./components/Chat.jsx";
import PasswordForm from "./components/PasswordForm.jsx";
import TableList from "./components/TableList.jsx";
import UploadBox from "./components/UploadBox.jsx";

/** Loads the settings first, and asks for the password if one is needed. */
export default function App() {
  const [info, setInfo] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(() => {
    setError(null);
    getInfo().then(setInfo, setError);
  }, []);

  useEffect(load, [load]);

  if (info) return <Workspace info={info} />;
  if (error?.status === 401) return <PasswordForm onSuccess={setInfo} />;
  if (error) {
    return (
      <main className="password error" role="alert">
        <p>{error.message}</p>
        <button onClick={load}>Try again</button>
      </main>
    );
  }
  return null;
}

function Workspace({ info }) {
  const [tables, setTables] = useState([]);
  const [openTable, setOpenTable] = useState(null);
  const [uploads, setUploads] = useState(0);
  const [error, setError] = useState(null);

  const loadTables = useCallback(async () => {
    try {
      setTables(await getTables());
      setError(null);
    } catch (problem) {
      setError(problem.message);
    }
  }, []);

  useEffect(() => {
    loadTables();
  }, [loadTables]);

  async function handleUploaded(table) {
    await loadTables();
    setOpenTable(table);
    setUploads((count) => count + 1);
  }

  return (
    <div className="layout">
      <aside>
        <h1>InsightAgent</h1>
        <UploadBox onUploaded={handleUploaded} maxMegabytes={info.max_upload_mb} />
        {info.demo && (
          <p className="muted small">
            This is a demo. Only you can see the files you upload here, and they are
            deleted later. Do not upload private data.
          </p>
        )}
        {error ? (
          <div className="error small" role="alert">
            <p>{error}</p>
            <button onClick={loadTables}>Try again</button>
          </div>
        ) : (
          // A new key after each upload makes the open summary load again.
          <TableList
            key={uploads}
            tables={tables}
            openTable={openTable}
            onToggle={setOpenTable}
          />
        )}
      </aside>
      <Chat />
    </div>
  );
}
