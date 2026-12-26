import { useRef, useState, type ChangeEvent, type DragEvent } from "react";
import { Loader2, Trash2, UploadCloud, X } from "lucide-react";
import type { DocumentItem } from "../types/api";

interface DocumentPanelProps {
  documents: DocumentItem[];
  uploading: boolean;
  uploadProgress: number;
  uploadingFileName: string | null;
  error: string | null;
  ragConfigured: boolean;
  onDismissError: () => void;
  onClose: () => void;
  onUpload: (file: File) => void;
  onRequestDelete: (doc: DocumentItem) => void;
}

type StatusFilter = "all" | "indexed" | "failed";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function DocumentPanel({
  documents,
  uploading,
  uploadProgress,
  uploadingFileName,
  error,
  ragConfigured,
  onDismissError,
  onClose,
  onUpload,
  onRequestDelete,
}: DocumentPanelProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [filter, setFilter] = useState<StatusFilter>("all");

  const indexedCount = documents.filter((d) => d.status === "indexed").length;
  const failedCount = documents.filter((d) => d.status === "failed").length;
  const visibleDocuments =
    filter === "all" ? documents : documents.filter((d) => d.status === filter);

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) onUpload(file);
    event.target.value = "";
  };

  const handleDrop = (event: DragEvent<HTMLDivElement>) => {
    event.preventDefault();
    setDragging(false);
    if (uploading) return;
    const file = event.dataTransfer.files?.[0];
    if (file) onUpload(file);
  };

  return (
    <aside className="doc-panel" aria-label="Document knowledge base">
      <div className="doc-panel-header">
        <div>
          <h2 className="doc-panel-title">Documents</h2>
          <div className="doc-panel-subtitle">
            {documents.length} {documents.length === 1 ? "file" : "files"} · {indexedCount} indexed
            {failedCount > 0 ? ` · ${failedCount} failed` : ""}
          </div>
        </div>
        <button
          type="button"
          className="icon-btn sm"
          onClick={onClose}
          title="Close document panel"
          aria-label="Close document panel"
        >
          <X size={17} />
        </button>
      </div>

      <div
        className={`dropzone ${dragging ? "dragging" : ""}`}
        role="button"
        tabIndex={0}
        onClick={() => !uploading && inputRef.current?.click()}
        onKeyDown={(e) => {
          if (!uploading && (e.key === "Enter" || e.key === " ")) {
            e.preventDefault();
            inputRef.current?.click();
          }
        }}
        onDragOver={(e) => {
          e.preventDefault();
          if (!uploading) setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={handleDrop}
      >
        <UploadCloud size={24} className="dropzone-icon" />
        <div className="dropzone-title">
          {uploading ? "Uploading & indexing..." : "Drop file or click to upload"}
        </div>
        <div className="dropzone-hint">Supports PDF, DOCX, TXT, and MD (up to 20 MB)</div>
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,.docx,.txt,.md"
          hidden
          onChange={handleFileChange}
          disabled={uploading}
        />
      </div>

      {uploading && (
        <div className="progress-card" role="status" aria-live="polite">
          <div className="progress-header">
            <span style={{ overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
              {uploadingFileName ?? "Uploading..."}
            </span>
            <span>{uploadProgress < 100 ? `${uploadProgress}%` : "Indexing"}</span>
          </div>
          <div className="progress-track">
            <div className="progress-fill" style={{ width: `${uploadProgress}%` }} />
          </div>
        </div>
      )}

      {!ragConfigured && (
        <div className="doc-notice">
          Document indexing requires Gemini embeddings and Supabase settings in{" "}
          <code>backend/.env</code>. Uploading before configuring keys will display a clear
          setup error instead of mocking results.
        </div>
      )}

      {error && (
        <div className="doc-error-box" role="alert">
          <span>{error}</span>
          <button
            type="button"
            className="icon-btn sm"
            onClick={onDismissError}
            aria-label="Dismiss error"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {documents.length > 0 && (
        <div className="doc-filter-tabs" role="tablist" aria-label="Filter documents by status">
          <button
            type="button"
            role="tab"
            aria-selected={filter === "all"}
            className={`doc-filter-tab ${filter === "all" ? "active" : ""}`}
            onClick={() => setFilter("all")}
          >
            All ({documents.length})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filter === "indexed"}
            className={`doc-filter-tab ${filter === "indexed" ? "active" : ""}`}
            onClick={() => setFilter("indexed")}
          >
            Indexed ({indexedCount})
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={filter === "failed"}
            className={`doc-filter-tab ${filter === "failed" ? "active" : ""}`}
            onClick={() => setFilter("failed")}
          >
            Failed ({failedCount})
          </button>
        </div>
      )}

      <div className="doc-list" role="list">
        {visibleDocuments.length === 0 ? (
          <div className="doc-empty">
            {documents.length === 0
              ? "No documents uploaded yet. Add PDF, DOCX, TXT, or MD files to build your personal knowledge base."
              : `No ${filter} documents.`}
          </div>
        ) : (
          visibleDocuments.map((doc) => (
            <div key={doc.id} className="doc-card" role="listitem">
              <div className="doc-card-row">
                <div className="doc-card-name-wrap">
                  <span className="doc-type-badge">{doc.file_type}</span>
                  <span className="doc-name" title={doc.filename}>
                    {doc.filename}
                  </span>
                </div>
                <button
                  type="button"
                  className="icon-btn sm danger"
                  onClick={() => onRequestDelete(doc)}
                  title="Delete document"
                  aria-label={`Delete ${doc.filename}`}
                >
                  <Trash2 size={14} />
                </button>
              </div>

              <div className="doc-meta">
                <span className={`doc-status ${doc.status}`}>
                  {(doc.status === "processing" || doc.status === "pending") && (
                    <Loader2 size={10} className="spinner" />
                  )}
                  {doc.status}
                </span>
                <span>{formatBytes(doc.file_size_bytes)}</span>
                <span>
                  {doc.chunk_count} {doc.chunk_count === 1 ? "chunk" : "chunks"}
                </span>
                {doc.page_count ? <span>{doc.page_count} pages</span> : null}
              </div>

              {doc.error_message && <div className="doc-card-error">{doc.error_message}</div>}
            </div>
          ))
        )}
      </div>
    </aside>
  );
}
