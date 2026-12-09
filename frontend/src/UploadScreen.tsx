import { FormEvent, useState } from "react";

import { createReview } from "./api";

export default function UploadScreen({ onStarted }: { onStarted: (id: number) => void }) {
  const [supplier, setSupplier] = useState("");
  const [partNumber, setPartNumber] = useState("");
  const [project, setProject] = useState("");
  const [synthetic, setSynthetic] = useState(true);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const review = await createReview({ supplier, partNumber, project, synthetic, files });
      onStarted(review.id);
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="card" onSubmit={submit}>
      <h1>Upload a supplier PPAP package</h1>
      <p className="muted">
        PDF, XLSX, XLS or DOCX. The drawing input is a machine-readable specification table (no OCR, no CAD).
      </p>
      <label>
        Supplier name
        <input value={supplier} onChange={(e) => setSupplier(e.target.value)} placeholder="e.g. Summit Tooling" />
      </label>
      <label>
        Part number
        <input value={partNumber} onChange={(e) => setPartNumber(e.target.value)} placeholder="e.g. ABC-100" />
      </label>
      <label>
        Project reference
        <input value={project} onChange={(e) => setProject(e.target.value)} placeholder="e.g. P-2041" />
      </label>
      <label>
        PPAP documents
        <input
          type="file"
          multiple
          accept=".pdf,.xlsx,.xls,.docx,.json"
          data-testid="file-input"
          onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
        />
      </label>
      {files.length > 0 && (
        <ul className="files" data-testid="file-list">
          {files.map((f) => (
            <li key={f.name}>
              {f.name} <span className="muted">({Math.round(f.size / 1024)} KB)</span>
            </li>
          ))}
        </ul>
      )}
      <label className="check">
        <input type="checkbox" checked={synthetic} onChange={(e) => setSynthetic(e.target.checked)} />
        These are synthetic / test documents (label the review and report SYNTHETIC)
      </label>
      {error && <p className="error">{error}</p>}
      <button type="submit" disabled={busy || files.length === 0}>
        {busy ? "Uploading..." : "Start PPAP Review"}
      </button>
    </form>
  );
}
