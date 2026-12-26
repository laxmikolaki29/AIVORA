import { useEffect, useRef } from "react";
import type { Message } from "../types/api";
import { MessageBubble } from "./MessageBubble";
import { WelcomeScreen } from "./WelcomeScreen";

interface ChatViewProps {
  messages: Message[];
  theme: "dark" | "light";
  streaming: boolean;
  onSelectPrompt: (prompt: string) => void;
  onRegenerate: () => void;
}

export function ChatView({
  messages,
  theme,
  streaming,
  onSelectPrompt,
  onRegenerate,
}: ChatViewProps) {
  const bottomRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, streaming]);

  const lastAssistantIndex = (() => {
    for (let i = messages.length - 1; i >= 0; i -= 1) {
      if (messages[i].role === "assistant") return i;
    }
    return -1;
  })();

  return (
    <div className="chat-scroll">
      <div className="chat-container">
        {messages.length === 0 ? (
          <WelcomeScreen onSelectPrompt={onSelectPrompt} />
        ) : (
          messages.map((msg, index) => (
            <MessageBubble
              key={msg.id}
              message={msg}
              theme={theme}
              isStreaming={streaming && index === messages.length - 1 && msg.role === "assistant"}
              canRegenerate={index === lastAssistantIndex && !streaming}
              onRegenerate={onRegenerate}
            />
          ))
        )}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}
