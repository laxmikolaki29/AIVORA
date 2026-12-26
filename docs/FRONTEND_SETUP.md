# AIVORA — Frontend Setup Guide

**Stack:** React 18 · TypeScript · Vite 6 · Modular CSS (neutral dark/light themes)

## Prerequisites

- Node.js `18+` (this machine has `v24.13.1`)
- npm `9+` (this machine has `11.8.0`)
- Backend server running on `http://127.0.0.1:8000`

## Installation (Windows PowerShell)

```powershell
cd c:\Aivora\frontend
npm install
```

## Running the Development Server

```powershell
cd c:\Aivora\frontend
npm run dev -- --host 127.0.0.1 --port 5173
```

Open http://127.0.0.1:5173. Vite automatically proxies all `/api/*` requests to `http://127.0.0.1:8000` (configured in `frontend/vite.config.ts`).

## Type Checking & Production Build

```powershell
cd c:\Aivora\frontend
npm run typecheck
npm run build
npm run preview
```

Output bundle (`dist/`):
- Code-splits `CodeBlockViewer` (`react-syntax-highlighter`) lazily so the initial main JS chunk stays compact (`~360 kB`, `~110 kB` gzipped).

## Security Note

- **Never** add API keys or `VITE_*` secrets to the frontend.
- All Gemini and Supabase communication occurs strictly inside the FastAPI backend.

## Key UI Components (`frontend/src/components/`)

| Component | Purpose |
|---|---|
| `Sidebar.tsx` | Brand lockup, New Chat, Search conversations, history list, Uploaded Documents card, Settings, Theme toggle |
| `WelcomeScreen.tsx` | Greeting (`"Hello! I'm Aivora."`) and suggested starter prompts |
| `ChatView.tsx` & `MessageBubble.tsx` | Streaming message thread, thinking indicator, Copy & Regenerate actions |
| `MarkdownMessage.tsx` & `CodeBlockViewer.tsx` | GFM Markdown & lazy-loaded syntax-highlighted code blocks with Copy button |
| `SourceReferences.tsx` | Expandable citation cards (`filename — Page X.` or filename only) |
| `Composer.tsx` | Auto-resizing multiline input, paperclip upload button, RAG toggle, Send/Stop |
| `DocumentPanel.tsx` | Drag-and-drop uploader, real XHR upload progress bar, All/Indexed/Failed filter tabs, delete confirmation |
| `SettingsModal.tsx` | Theme switch, RAG default toggle, live read-only `/api/health` status |
| `RenameModal.tsx` & `ConfirmModal.tsx` | Accessible in-app dialogs (Escape/backdrop close) |
