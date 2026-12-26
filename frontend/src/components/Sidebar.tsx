import { useMemo, useState } from "react";
import {
  FileText,
  MessageSquare,
  Moon,
  PanelLeftClose,
  Pencil,
  Plus,
  Search,
  Settings,
  Sun,
  Trash2,
  X,
} from "lucide-react";
import type { ConversationSummary, HealthStatus } from "../types/api";
import { AivoraLogo } from "./AivoraLogo";

interface SidebarProps {
  collapsed: boolean;
  mobileOpen: boolean;
  theme: "dark" | "light";
  conversations: ConversationSummary[];
  activeId: string | null;
  documentCount: number;
  docPanelOpen: boolean;
  health: HealthStatus | null;
  backendReachable: boolean;
  onCollapseDesktop: () => void;
  onNewChat: () => void;
  onSelectConversation: (id: string) => void;
  onRequestRename: (id: string, currentTitle: string) => void;
  onRequestDelete: (id: string, title: string) => void;
  onToggleDocuments: () => void;
  onOpenSettings: () => void;
  onToggleTheme: () => void;
}

export function Sidebar({
  collapsed,
  mobileOpen,
  theme,
  conversations,
  activeId,
  documentCount,
  docPanelOpen,
  health,
  backendReachable,
  onCollapseDesktop,
  onNewChat,
  onSelectConversation,
  onRequestRename,
  onRequestDelete,
  onToggleDocuments,
  onOpenSettings,
  onToggleTheme,
}: SidebarProps) {
  const [search, setSearch] = useState("");

  const filteredConversations = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return conversations;
    return conversations.filter((conv) => conv.title.toLowerCase().includes(query));
  }, [conversations, search]);

  const statusDotClass = !backendReachable
    ? "offline"
    : health && health.missing_env_vars.length === 0
      ? "ok"
      : "";

  return (
    <aside
      className={`sidebar ${collapsed ? "collapsed" : ""} ${mobileOpen ? "mobile-open" : ""}`}
      aria-label="Sidebar navigation"
    >
      <div className="sidebar-top">
        <div className="brand-lockup">
          <AivoraLogo size={32} />
          <div className="brand-text">
            <div className="brand-name">AIVORA</div>
            <div className="brand-tagline">Intelligence That Understands You.</div>
          </div>
        </div>
        <button
          type="button"
          className="icon-btn sm"
          onClick={onCollapseDesktop}
          title="Collapse sidebar"
          aria-label="Collapse sidebar"
        >
          <PanelLeftClose size={17} />
        </button>
      </div>

      <button type="button" className="new-chat-btn" onClick={onNewChat}>
        <span className="new-chat-btn-left">
          <Plus size={16} />
          <span>New Chat</span>
        </span>
      </button>

      <div className="sidebar-search">
        <Search size={14} className="sidebar-search-icon" />
        <input
          type="search"
          className="sidebar-search-input"
          placeholder="Search conversations..."
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          aria-label="Search conversations"
        />
        {search && (
          <button
            type="button"
            className="icon-btn sm sidebar-search-clear"
            onClick={() => setSearch("")}
            aria-label="Clear search"
          >
            <X size={13} />
          </button>
        )}
      </div>

      <div className="sidebar-section-label">
        <span>Conversations</span>
        <span>{filteredConversations.length}</span>
      </div>

      <div className="conversation-list" role="list">
        {filteredConversations.length === 0 ? (
          <div className="conversation-empty">
            {search.trim()
              ? "No matching conversations."
              : "Your conversation history will appear here."}
          </div>
        ) : (
          filteredConversations.map((conv) => (
            <div
              key={conv.id}
              role="listitem"
              className={`conversation-item ${conv.id === activeId ? "active" : ""}`}
              onClick={() => onSelectConversation(conv.id)}
              tabIndex={0}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelectConversation(conv.id);
                }
              }}
            >
              <div className="conversation-item-main">
                <MessageSquare size={14} className="conversation-icon" />
                <span className="conversation-title" title={conv.title}>
                  {conv.title}
                </span>
              </div>

              <div className="conversation-actions" onClick={(e) => e.stopPropagation()}>
                <button
                  type="button"
                  className="icon-btn sm"
                  onClick={() => onRequestRename(conv.id, conv.title)}
                  title="Rename conversation"
                  aria-label={`Rename ${conv.title}`}
                >
                  <Pencil size={13} />
                </button>
                <button
                  type="button"
                  className="icon-btn sm danger"
                  onClick={() => onRequestDelete(conv.id, conv.title)}
                  title="Delete conversation"
                  aria-label={`Delete ${conv.title}`}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            </div>
          ))
        )}
      </div>

      <div className="sidebar-section-label">
        <span>Knowledge Base</span>
      </div>

      <button
        type="button"
        className={`sidebar-docs-card ${docPanelOpen ? "active" : ""}`}
        onClick={onToggleDocuments}
      >
        <span className="sidebar-docs-left">
          <FileText size={15} />
          <span>Uploaded Documents</span>
        </span>
        <span className="count-badge">{documentCount}</span>
      </button>

      <div className="sidebar-footer">
        <button type="button" className="sidebar-footer-btn" onClick={onOpenSettings}>
          <span className="sidebar-footer-btn-left">
            <Settings size={15} />
            <span>Settings</span>
          </span>
          <span
            className={`status-dot ${statusDotClass}`}
            title={
              !backendReachable
                ? "Backend offline"
                : health && health.missing_env_vars.length === 0
                  ? "All services configured"
                  : "API configuration pending"
            }
          />
        </button>

        <button type="button" className="sidebar-footer-btn" onClick={onToggleTheme}>
          <span className="sidebar-footer-btn-left">
            {theme === "dark" ? <Sun size={15} /> : <Moon size={15} />}
            <span>{theme === "dark" ? "Light Theme" : "Dark Theme"}</span>
          </span>
        </button>
      </div>
    </aside>
  );
}
