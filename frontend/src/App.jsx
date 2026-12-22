import { useCallback, useEffect, useState } from "react";
import { getTables } from "./api.js";
import Chat from "./components/Chat.jsx";
import TableList from "./components/TableList.jsx";
import UploadBox from "./components/UploadBox.jsx";

export default function App() {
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
        <UploadBox onUploaded={handleUploaded} />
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
