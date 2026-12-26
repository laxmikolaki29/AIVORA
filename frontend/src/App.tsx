import { useCallback, useEffect, useState } from "react";
import {
  AlertTriangle,
  FileText,
  Menu,
  Moon,
  PanelLeftOpen,
  Settings,
  Sun,
  X,
} from "lucide-react";
import { api } from "./api/client";
import { ChatView } from "./components/ChatView";
import { Composer } from "./components/Composer";
import { ConfirmModal } from "./components/ConfirmModal";
import { DocumentPanel } from "./components/DocumentPanel";
import { RenameModal } from "./components/RenameModal";
import { SettingsModal } from "./components/SettingsModal";
import { Sidebar } from "./components/Sidebar";
import { useChatStream } from "./hooks/useChatStream";
import { useConversations } from "./hooks/useConversations";
import { useDocuments } from "./hooks/useDocuments";
import type { DocumentItem, HealthStatus } from "./types/api";

const THEME_STORAGE_KEY = "aivora-theme";

function getInitialTheme(): "dark" | "light" {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    // Ignore storage errors
  }
  return "dark";
}

export default function App() {
  const [theme, setTheme] = useState<"dark" | "light">(getInitialTheme);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);
  const [docPanelOpen, setDocPanelOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [useRag, setUseRag] = useState(true);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [backendChecked, setBackendChecked] = useState(false);

  const [renameTarget, setRenameTarget] = useState<{ id: string; title: string } | null>(null);
  const [deleteConvTarget, setDeleteConvTarget] = useState<{ id: string; title: string } | null>(
    null,
  );
  const [deleteDocTarget, setDeleteDocTarget] = useState<DocumentItem | null>(null);

  const conversationsHook = useConversations();
  const documentsHook = useDocuments();

  const onConversationUpdated = useCallback(() => {
    void conversationsHook.refresh();
  }, [conversationsHook.refresh]);

  const chat = useChatStream({ onConversationUpdated });

  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme);
    } catch {
      // Ignore storage errors
    }
  }, [theme]);

  const refreshHealth = useCallback(() => {
    api
      .getHealth()
      .then((data) => {
        setHealth(data);
        setBackendChecked(true);
      })
      .catch(() => {
        setHealth(null);
        setBackendChecked(true);
      });
  }, []);

  useEffect(() => {
    refreshHealth();
  }, [refreshHealth]);

  useEffect(() => {
    if (settingsOpen) {
      refreshHealth();
    }
  }, [settingsOpen, refreshHealth]);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === "dark" ? "light" : "dark"));
  }, []);

  const handleSelectConversation = async (id: string) => {
    await chat.loadConversation(id);
    setMobileSidebarOpen(false);
  };

  const handleConfirmRename = async (nextTitle: string) => {
    if (!renameTarget) return;
    try {
      await conversationsHook.renameConversation(renameTarget.id, nextTitle);
      if (chat.activeConversationId === renameTarget.id) {
        chat.setActiveTitle(nextTitle);
      }
      setRenameTarget(null);
    } catch (err) {
      chat.setError(err instanceof Error ? err.message : "Failed to rename conversation.");
      setRenameTarget(null);
    }
  };

  const handleConfirmDeleteConversation = async () => {
    if (!deleteConvTarget) return;
    try {
      await conversationsHook.deleteConversation(deleteConvTarget.id);
      if (chat.activeConversationId === deleteConvTarget.id) {
        chat.startNewChat();
      }
      setDeleteConvTarget(null);
    } catch (err) {
      chat.setError(err instanceof Error ? err.message : "Failed to delete conversation.");
      setDeleteConvTarget(null);
    }
  };

  const handleConfirmDeleteDocument = async () => {
    if (!deleteDocTarget) return;
    await documentsHook.remove(deleteDocTarget.id);
    setDeleteDocTarget(null);
  };

  const handleUploadFromComposer = (file: File) => {
    setDocPanelOpen(true);
    void documentsHook.upload(file);
  };

  const backendReachable = health !== null;
  const missingEnvVars = health?.missing_env_vars ?? [];
  const missingConfig = backendReachable && missingEnvVars.length > 0;
  const ragConfigured = Boolean(
    health?.gemini_embeddings_configured && health?.supabase_configured,
  );

  return (
    <div className="app-shell">
      <div
        className={`mobile-backdrop ${mobileSidebarOpen || docPanelOpen ? "visible" : ""}`}
        onClick={() => {
          setMobileSidebarOpen(false);
          if (window.innerWidth <= 1080) {
            setDocPanelOpen(false);
          }
        }}
      />

      <Sidebar
        collapsed={sidebarCollapsed}
        mobileOpen={mobileSidebarOpen}
        theme={theme}
        conversations={conversationsHook.conversations}
        activeId={chat.activeConversationId}
        documentCount={documentsHook.documents.length}
        docPanelOpen={docPanelOpen}
        health={health}
        backendReachable={backendReachable}
        onCollapseDesktop={() => {
          if (window.innerWidth <= 780) {
            setMobileSidebarOpen(false);
          } else {
            setSidebarCollapsed(true);
          }
        }}
        onNewChat={() => {
          chat.startNewChat();
          setMobileSidebarOpen(false);
        }}
        onSelectConversation={(id) => void handleSelectConversation(id)}
        onRequestRename={(id, title) => setRenameTarget({ id, title })}
        onRequestDelete={(id, title) => setDeleteConvTarget({ id, title })}
        onToggleDocuments={() => {
          setDocPanelOpen((prev) => !prev);
          setMobileSidebarOpen(false);
        }}
        onOpenSettings={() => {
          setSettingsOpen(true);
          setMobileSidebarOpen(false);
        }}
        onToggleTheme={toggleTheme}
      />

      <main className="main-area">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="icon-btn"
              onClick={() => {
                if (window.innerWidth <= 780) {
                  setMobileSidebarOpen((prev) => !prev);
                } else {
                  setSidebarCollapsed((prev) => !prev);
                }
              }}
              title="Toggle sidebar"
              aria-label="Toggle sidebar"
            >
              {sidebarCollapsed ? <PanelLeftOpen size={18} /> : <Menu size={18} />}
            </button>
            <div className="topbar-title">
              {chat.activeConversationId ? chat.activeTitle : "AIVORA"}
            </div>
          </div>

          <div className="topbar-right">
            <button
              type="button"
              className={`chip-btn ${docPanelOpen ? "active" : ""}`}
              onClick={() => setDocPanelOpen((prev) => !prev)}
              aria-expanded={docPanelOpen}
            >
              <FileText size={14} />
              <span className="chip-label-desktop">Documents</span>
              <span>({documentsHook.documents.length})</span>
            </button>

            <button
              type="button"
              className="icon-btn"
              onClick={toggleTheme}
              title={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
              aria-label={`Switch to ${theme === "dark" ? "light" : "dark"} theme`}
            >
              {theme === "dark" ? <Sun size={17} /> : <Moon size={17} />}
            </button>

            <button
              type="button"
              className="icon-btn"
              onClick={() => setSettingsOpen(true)}
              title="Settings"
              aria-label="Open settings"
            >
              <Settings size={17} />
            </button>
          </div>
        </header>

        {(backendChecked && !backendReachable) || missingConfig || chat.error ? (
          <div className="banner-stack">
            {backendChecked && !backendReachable && (
              <div className="banner banner-error" role="alert">
                <div className="banner-content">
                  <AlertTriangle size={16} />
                  <span>
                    Unable to reach the FastAPI backend at <code>/api</code>. Start the backend
                    server to enable SQLite history, uploads, and live AI chat.
                  </span>
                </div>
              </div>
            )}

            {missingConfig && (
              <div className="banner banner-warning" role="status">
                <div className="banner-content">
                  <AlertTriangle size={16} />
                  <span>
                    API configuration pending in <code>backend/.env</code>:{" "}
                    <code>{missingEnvVars.join(", ")}</code>. Chat and document indexing will
                    activate once configured.
                  </span>
                </div>
              </div>
            )}

            {chat.error && (
              <div className="banner banner-error" role="alert">
                <div className="banner-content">
                  <AlertTriangle size={16} />
                  <span>{chat.error}</span>
                </div>
                <button
                  type="button"
                  className="icon-btn sm"
                  onClick={() => chat.setError(null)}
                  aria-label="Dismiss error"
                >
                  <X size={14} />
                </button>
              </div>
            )}
          </div>
        ) : null}

        <ChatView
          messages={chat.messages}
          theme={theme}
          streaming={chat.streaming}
          onSelectPrompt={(prompt) => void chat.sendMessage(prompt, useRag)}
          onRegenerate={() => void chat.regenerateLastResponse(useRag)}
        />

        <Composer
          streaming={chat.streaming}
          uploading={documentsHook.uploading}
          useRag={useRag}
          onToggleRag={() => setUseRag((prev) => !prev)}
          onSend={(text) => void chat.sendMessage(text, useRag)}
          onStop={chat.stopStreaming}
          onUploadFile={handleUploadFromComposer}
        />
      </main>

      {docPanelOpen && (
        <DocumentPanel
          documents={documentsHook.documents}
          uploading={documentsHook.uploading}
          uploadProgress={documentsHook.uploadProgress}
          uploadingFileName={documentsHook.uploadingFileName}
          error={documentsHook.error}
          ragConfigured={ragConfigured}
          onDismissError={() => documentsHook.setError(null)}
          onClose={() => setDocPanelOpen(false)}
          onUpload={(file) => void documentsHook.upload(file)}
          onRequestDelete={(doc) => setDeleteDocTarget(doc)}
        />
      )}

      {renameTarget && (
        <RenameModal
          initialTitle={renameTarget.title}
          onConfirm={(nextTitle) => void handleConfirmRename(nextTitle)}
          onClose={() => setRenameTarget(null)}
        />
      )}

      {deleteConvTarget && (
        <ConfirmModal
          title="Delete conversation?"
          description={`"${deleteConvTarget.title}" and all its messages will be permanently removed from local SQLite storage.`}
          onConfirm={() => void handleConfirmDeleteConversation()}
          onClose={() => setDeleteConvTarget(null)}
        />
      )}

      {deleteDocTarget && (
        <ConfirmModal
          title="Delete document?"
          description={`"${deleteDocTarget.filename}" will be removed from local storage and its vectors deleted from Supabase if indexed.`}
          onConfirm={() => void handleConfirmDeleteDocument()}
          onClose={() => setDeleteDocTarget(null)}
        />
      )}

      {settingsOpen && (
        <SettingsModal
          theme={theme}
          useRag={useRag}
          health={health}
          backendReachable={backendReachable}
          onToggleTheme={toggleTheme}
          onToggleRag={() => setUseRag((prev) => !prev)}
          onClose={() => setSettingsOpen(false)}
        />
      )}
    </div>
  );
}
