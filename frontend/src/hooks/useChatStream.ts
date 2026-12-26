import { useCallback, useRef, useState } from "react";
import { api } from "../api/client";
import type { Citation, Message } from "../types/api";

interface UseChatStreamOptions {
  onConversationUpdated: (conversationId: string, title: string) => void;
}

export function useChatStream({ onConversationUpdated }: UseChatStreamOptions) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(null);
  const [activeTitle, setActiveTitle] = useState("New Chat");
  const [streaming, setStreaming] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const loadConversation = useCallback(async (id: string) => {
    setError(null);
    try {
      const detail = await api.getConversation(id);
      setActiveConversationId(detail.id);
      setActiveTitle(detail.title);
      setMessages(detail.messages);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load conversation.");
    }
  }, []);

  const startNewChat = useCallback(() => {
    abortRef.current?.abort();
    setStreaming(false);
    setError(null);
    setActiveConversationId(null);
    setActiveTitle("New Chat");
    setMessages([]);
  }, []);

  const stopStreaming = useCallback(() => {
    abortRef.current?.abort();
    setStreaming(false);
  }, []);

  const sendMessage = useCallback(
    async (text: string, useRag: boolean) => {
      const trimmed = text.trim();
      if (!trimmed || streaming) return;

      setError(null);
      setStreaming(true);

      const tempAssistantId = `temp-assistant-${Date.now()}`;
      let pendingCitations: Citation[] = [];
      const controller = new AbortController();
      abortRef.current = controller;

      try {
        await api.streamChat(
          {
            conversation_id: activeConversationId,
            message: trimmed,
            use_rag: useRag,
          },
          {
            onMeta(data) {
              setActiveConversationId(data.conversation_id);
              setActiveTitle(data.conversation_title);
              onConversationUpdated(data.conversation_id, data.conversation_title);
              const placeholder: Message = {
                id: tempAssistantId,
                conversation_id: data.conversation_id,
                role: "assistant",
                content: "",
                rag_used: false,
                citations: [],
                model_used: null,
                created_at: new Date().toISOString(),
              };
              setMessages((prev) => [...prev, data.user_message, placeholder]);
            },
            onCitations(citations) {
              pendingCitations = citations;
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === tempAssistantId ? { ...msg, rag_used: true, citations } : msg,
                ),
              );
            },
            onToken(delta) {
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === tempAssistantId ? { ...msg, content: msg.content + delta } : msg,
                ),
              );
            },
            onDone(data) {
              setMessages((prev) =>
                prev.map((msg) => (msg.id === tempAssistantId ? data.assistant_message : msg)),
              );
              onConversationUpdated(data.conversation_id, data.conversation_title);
            },
            onError(message) {
              setError(message);
              setMessages((prev) =>
                prev.filter((msg) => !(msg.id === tempAssistantId && !msg.content)),
              );
            },
          },
          controller.signal,
        );
      } catch (err) {
        if ((err as Error).name !== "AbortError") {
          setError(err instanceof Error ? err.message : "Failed to reach the backend server.");
          setMessages((prev) =>
            prev.filter(
              (msg) => !(msg.id === tempAssistantId && !msg.content && pendingCitations.length === 0),
            ),
          );
        }
      } finally {
        setStreaming(false);
        abortRef.current = null;
      }
    },
    [activeConversationId, onConversationUpdated, streaming],
  );

  const regenerateLastResponse = useCallback(
    async (useRag: boolean) => {
      if (streaming) return;
      for (let i = messages.length - 1; i >= 0; i -= 1) {
        if (messages[i].role === "user") {
          await sendMessage(messages[i].content, useRag);
          return;
        }
      }
    },
    [messages, sendMessage, streaming],
  );

  return {
    messages,
    activeConversationId,
    activeTitle,
    streaming,
    error,
    setError,
    setActiveTitle,
    loadConversation,
    startNewChat,
    stopStreaming,
    sendMessage,
    regenerateLastResponse,
  };
}
