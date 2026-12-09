import { DragEvent, FormEvent, useState } from "react";

import { createReview, testDataUrl } from "./api";

const ACCEPT = [".pdf", ".xlsx", ".xls", ".docx", ".json"];

const CHECKS: [string, string][] = [
  ["Cross-document consistency", "Part number, revision, material and special characteristics agree across all documents."],
  ["Drawing vs inspection", "Every measured value is checked against the drawing tolerance with exact decimal maths."],
  ["PFMEA vs Control Plan", "Every failure mode has a control; high-severity gaps are raised first."],
];

const EXPECTED_DOCS = [
  "Engineering drawing (or a verified spec .json)",
  "Process flow diagram",
  "PFMEA",
  "Control plan",
  "Dimensional inspection report",
  "Material test report",
];

function fileKind(name: string): string {
  const ext = name.slice(name.lastIndexOf(".")).toLowerCase();
  return { ".pdf": "PDF", ".xlsx": "Excel", ".xls": "Excel", ".docx": "Word", ".json": "Spec" }[ext] ?? "?";
}

export default function UploadScreen({ onStarted }: { onStarted: (id: number) => void }) {
  const [supplier, setSupplier] = useState("");
  const [partNumber, setPartNumber] = useState("");
  const [project, setProject] = useState("");
  const [synthetic, setSynthetic] = useState(true);
  const [files, setFiles] = useState<File[]>([]);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function addFiles(list: FileList | null) {
    const incoming = Array.from(list ?? []);
    const bad = incoming.filter((f) => !ACCEPT.some((ext) => f.name.toLowerCase().endsWith(ext)));
    setError(bad.length ? `Not supported: ${bad.map((f) => f.name).join(", ")}. Use ${ACCEPT.join(", ")}.` : null);
    const ok = incoming.filter((f) => !bad.includes(f));
    setFiles((prev) => [...prev.filter((p) => !ok.some((f) => f.name === p.name)), ...ok]);
  }

  function onDrop(e: DragEvent) {
    e.preventDefault();
    setDragging(false);
    addFiles(e.dataTransfer.files);
  }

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
    <div className="stack">
    <div className="card test-data">
      <div className="grow">
        <strong>No documents at hand? Try the sample packages.</strong>
        <div className="muted small">
          6 synthetic PPAP packages (invented suppliers). The README inside says what to type in each field and which
          findings each package should produce.
        </div>
      </div>
      <a className="button primary" href={testDataUrl} download data-testid="download-test-data">
        ⬇ Download test data (ZIP)
      </a>
    </div>
    <div className="upload-layout">
      <form className="card form" onSubmit={submit}>
        <h1>Start a PPAP review</h1>
        <p className="muted">Enter the package details, add all documents of one PPAP submission, then start.</p>

        <div className="field">
          <label htmlFor="supplier">Supplier name</label>
          <input id="supplier" value={supplier} onChange={(e) => setSupplier(e.target.value)}
                 placeholder="e.g. Summit Tooling" />
          <small>As shown on the PSW cover sheet or the drawing title block. Printed on the report.</small>
        </div>
        <div className="field">
          <label htmlFor="part">
            Part number <span className="tag">checked</span>
          </label>
          <input id="part" value={partNumber} onChange={(e) => setPartNumber(e.target.value)}
                 placeholder="e.g. ABC-100" />
          <small>The part you expect in this package. If the documents show a different number, you get a finding.</small>
        </div>
        <div className="field">
          <label htmlFor="project">
            Project reference <span className="tag light">optional</span>
          </label>
          <input id="project" value={project} onChange={(e) => setProject(e.target.value)}
                 placeholder="e.g. PPAP-2041" />
          <small>Your own internal reference (project or PO number). Only printed on the report.</small>
        </div>

        <div className="field">
          <label>PPAP documents</label>
          <label
            className={`dropzone${dragging ? " over" : ""}`}
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={onDrop}
          >
            <input
              type="file"
              multiple
              accept={ACCEPT.join(",")}
              data-testid="file-input"
              onChange={(e) => {
                addFiles(e.target.files);
                e.target.value = "";
              }}
            />
            <span className="drop-title">Drag files here or click to choose</span>
            <span className="muted">PDF, Excel (XLSX/XLS), Word (DOCX), or a verified drawing spec (JSON)</span>
          </label>
        </div>

        {files.length > 0 && (
          <ul className="files" data-testid="file-list">
            {files.map((f) => (
              <li key={f.name}>
                <span className={`kind k-${fileKind(f.name).toLowerCase()}`}>{fileKind(f.name)}</span>
                <span className="fname">{f.name}</span>
                <span className="muted">{Math.max(1, Math.round(f.size / 1024))} KB</span>
                <button type="button" className="link" aria-label={`Remove ${f.name}`}
                        onClick={() => setFiles(files.filter((x) => x !== f))}>
                  Remove
                </button>
              </li>
            ))}
          </ul>
        )}

        <label className="check">
          <input type="checkbox" checked={synthetic} onChange={(e) => setSynthetic(e.target.checked)} />
          <span>
            These are synthetic / test documents
            <small>The dashboard and report will be labelled SYNTHETIC.</small>
          </span>
        </label>

        {error && <p className="error">{error}</p>}
        <button type="submit" className="primary big-btn" disabled={busy || files.length === 0}>
          {busy ? "Uploading..." : files.length ? `Start PPAP Review (${files.length} files)` : "Add documents to start"}
        </button>
      </form>

      <aside className="stack">
        <div className="card">
          <h2>What the review checks</h2>
          <ol className="checks">
            {CHECKS.map(([title, text]) => (
              <li key={title}>
                <strong>
                  {CHECKS.findIndex(([t]) => t === title) + 1}. {title}
                </strong>
                <span className="muted">{text}</span>
              </li>
            ))}
          </ol>
        </div>
        <div className="card">
          <h2>Documents to include</h2>
          <ul className="plain">
            {EXPECTED_DOCS.map((d) => (
              <li key={d}>{d}</li>
            ))}
          </ul>
          <p className="muted small">
            Any other file (PSW, letters) is accepted and shown as "Other". Scanned PDFs cannot be read and are
            flagged for manual review.
          </p>
        </div>
      </aside>
    </div>
    </div>
  );
}
