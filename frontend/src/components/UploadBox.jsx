import { useState } from "react";
import { uploadCsv } from "../api.js";
import { count } from "../format.js";
import Icon from "./Icon.jsx";

/** Choose or drop a CSV file and send it to the backend. */
export default function UploadBox({ onUploaded, maxMegabytes }) {
  const [status, setStatus] = useState(null); // { kind, text }
  const [dragging, setDragging] = useState(false);
  const busy = status?.kind === "busy";

  async function upload(file) {
    if (!file || busy) return;
    setStatus({ kind: "busy", text: `Uploading ${file.name}…` });
    try {
      const result = await uploadCsv(file);
      const action = result.replaced ? "Replaced" : "Added";
      setStatus({
        kind: "done",
        text: `${action} ${result.table} with ${count(result.row_count, "row")}.`,
      });
      onUploaded(result.table);
    } catch (error) {
      setStatus({ kind: "error", text: error.message });
    }
  }

  return (
    <section>
      <label
        className={dragging ? "upload dragging" : "upload"}
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(event) => {
          event.preventDefault();
          setDragging(false);
          upload(event.dataTransfer.files[0]);
        }}
      >
        <Icon name="upload" size={22} />
        <strong>Upload a CSV file</strong>
        <span className="muted small">
          Click to choose, or drop it here. Up to {maxMegabytes} MB.
        </span>
        <input
          type="file"
          accept=".csv"
          disabled={busy}
          onChange={(event) => {
            upload(event.target.files[0]);
            event.target.value = ""; // so the same file can be chosen again
          }}
        />
      </label>
      <p className={status?.kind === "error" ? "error small" : "small"} role="status">
        {status?.text}
      </p>
    </section>
  );
}
