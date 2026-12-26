import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { ArrowUp, BookOpen, Paperclip, Square } from "lucide-react";

interface ComposerProps {
  streaming: boolean;
  uploading: boolean;
  useRag: boolean;
  onToggleRag: () => void;
  onSend: (text: string) => void;
  onStop: () => void;
  onUploadFile: (file: File) => void;
}

export function Composer({
  streaming,
  uploading,
  useRag,
  onToggleRag,
  onSend,
  onStop,
  onUploadFile,
}: ComposerProps) {
  const [value, setValue] = useState("");
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [value]);

  const submit = () => {
    const trimmed = value.trim();
    if (!trimmed || streaming) return;
    onSend(trimmed);
    setValue("");
  };

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    submit();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submit();
    }
  };

  const handleFilePicked = (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0];
    if (file) {
      onUploadFile(file);
    }
    event.target.value = "";
  };

  return (
    <div className="composer-area">
      <form className="composer-shell" onSubmit={handleSubmit}>
        <textarea
          ref={textareaRef}
          className="composer-input"
          rows={1}
          placeholder="Message Aivora..."
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={handleKeyDown}
          aria-label="Message input"
        />

        <div className="composer-bar">
          <div className="composer-tools">
            <button
              type="button"
              className="icon-btn"
              onClick={() => fileInputRef.current?.click()}
              disabled={uploading}
              title="Upload document (PDF, DOCX, TXT, MD)"
              aria-label="Upload document"
            >
              <Paperclip size={17} />
            </button>
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.txt,.md"
              hidden
              onChange={handleFilePicked}
              disabled={uploading}
            />

            <button
              type="button"
              className={`chip-btn ${useRag ? "active" : ""}`}
              onClick={onToggleRag}
              title="Toggle document knowledge retrieval (RAG)"
              aria-pressed={useRag}
            >
              <BookOpen size={13} />
              <span>Knowledge Base</span>
              <span className="chip-label-desktop">{useRag ? "ON" : "OFF"}</span>
            </button>
          </div>

          {streaming ? (
            <button
              type="button"
              className="send-control stop"
              onClick={onStop}
              aria-label="Stop generating"
            >
              <Square size={12} fill="currentColor" />
              <span>Stop</span>
            </button>
          ) : (
            <button
              type="submit"
              className="send-control"
              disabled={!value.trim()}
              aria-label="Send message"
            >
              <ArrowUp size={16} strokeWidth={2.4} />
              <span>Send</span>
            </button>
          )}
        </div>
      </form>
      <div className="composer-footnote">
        Aivora may make mistakes. Verify important details against cited source documents.
      </div>
    </div>
  );
}
