import { Moon, Sun } from "lucide-react";
import type { HealthStatus } from "../types/api";
import { Modal } from "./Modal";

interface SettingsModalProps {
  theme: "dark" | "light";
  useRag: boolean;
  health: HealthStatus | null;
  backendReachable: boolean;
  onToggleTheme: () => void;
  onToggleRag: () => void;
  onClose: () => void;
}

export function SettingsModal({
  theme,
  useRag,
  health,
  backendReachable,
  onToggleTheme,
  onToggleRag,
  onClose,
}: SettingsModalProps) {
  return (
    <Modal
      title="Settings"
      onClose={onClose}
      footer={
        <button type="button" className="btn btn-primary" onClick={onClose}>
          Done
        </button>
      }
    >
      <div>
        <div className="settings-row">
          <div>
            <div className="settings-label">Appearance</div>
            <div className="settings-desc">Switch between light and dark neutral themes.</div>
          </div>
          <button type="button" className="btn" onClick={onToggleTheme}>
            {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
            {theme === "dark" ? "Light mode" : "Dark mode"}
          </button>
        </div>

        <div className="settings-row">
          <div>
            <div className="settings-label">Knowledge Base (RAG)</div>
            <div className="settings-desc">
              Retrieve context from indexed documents when sending messages.
            </div>
          </div>
          <button
            type="button"
            className={`chip-btn ${useRag ? "active" : ""}`}
            onClick={onToggleRag}
          >
            {useRag ? "Enabled" : "Disabled"}
          </button>
        </div>
      </div>

      <div>
        <div className="settings-label" style={{ marginBottom: 8 }}>
          System Connection Status
        </div>
        <div className="status-grid">
          <span>FastAPI Backend</span>
          <span className="status-value">
            <span className={`status-dot ${backendReachable ? "ok" : "offline"}`} />
            {backendReachable ? "Connected" : "Offline"}
          </span>

          <span>SQLite Database</span>
          <span className="status-value">
            <span className={`status-dot ${health?.database_connected ? "ok" : ""}`} />
            {health?.database_connected ? "Ready" : "Unavailable"}
          </span>

          <span>Gemini Language Model</span>
          <span className="status-value">
            <span className={`status-dot ${health?.gemini_configured ? "ok" : ""}`} />
            {health?.gemini_configured ? "Configured" : "Pending env key"}
          </span>

          <span>Gemini Embeddings</span>
          <span className="status-value">
            <span className={`status-dot ${health?.gemini_embeddings_configured ? "ok" : ""}`} />
            {health?.gemini_embeddings_configured ? "Configured" : "Pending env key"}
          </span>

          <span>Supabase Vector DB (pgvector)</span>
          <span className="status-value">
            <span className={`status-dot ${health?.supabase_configured ? "ok" : ""}`} />
            {health?.supabase_configured ? "Configured" : "Pending env key"}
          </span>
        </div>

        {health && health.missing_env_vars.length > 0 && (
          <div className="doc-notice" style={{ marginTop: 10 }}>
            Add these variables to <code>backend/.env</code> to activate live AI and RAG:{" "}
            <code>{health.missing_env_vars.join(", ")}</code>. Keys remain exclusively on the
            backend and are never exposed in browser code.
          </div>
        )}
      </div>
    </Modal>
  );
}
