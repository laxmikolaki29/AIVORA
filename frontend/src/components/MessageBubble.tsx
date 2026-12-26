import { useState } from "react";
import { Check, Copy, RotateCcw } from "lucide-react";
import type { Message } from "../types/api";
import { AivoraLogo } from "./AivoraLogo";
import { MarkdownMessage } from "./MarkdownMessage";
import { SourceReferences } from "./SourceReferences";

interface MessageBubbleProps {
  message: Message;
  theme: "dark" | "light";
  isStreaming: boolean;
  canRegenerate: boolean;
  onRegenerate?: () => void;
}

export function MessageBubble({
  message,
  theme,
  isStreaming,
  canRegenerate,
  onRegenerate,
}: MessageBubbleProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard API may be unavailable in restricted contexts
    }
  };

  if (message.role === "user") {
    return (
      <div className="message-row user">
        <div className="message-body">{message.content}</div>
      </div>
    );
  }

  const waitingForFirstToken = isStreaming && !message.content;

  return (
    <div className="message-row assistant">
      <AivoraLogo size={30} />
      <div className="message-body">
        {waitingForFirstToken ? (
          <div className="thinking-indicator" role="status" aria-label="Generating response">
            <span className="thinking-dot" />
            <span className="thinking-dot" />
            <span className="thinking-dot" />
          </div>
        ) : (
          <MarkdownMessage content={message.content} theme={theme} />
        )}

        <SourceReferences citations={message.citations} />

        {!isStreaming && message.content && (
          <div className="message-actions">
            <button
              type="button"
              className={`message-action-btn ${copied ? "copied" : ""}`}
              onClick={() => void handleCopy()}
              aria-label="Copy response"
            >
              {copied ? <Check size={13} /> : <Copy size={13} />}
              <span>{copied ? "Copied" : "Copy"}</span>
            </button>

            {canRegenerate && onRegenerate && (
              <button
                type="button"
                className="message-action-btn"
                onClick={onRegenerate}
                aria-label="Regenerate response"
              >
                <RotateCcw size={13} />
                <span>Regenerate</span>
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
