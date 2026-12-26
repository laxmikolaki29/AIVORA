import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { ConversationSummary } from "../types/api";

export function useConversations() {
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [loading, setLoading] = useState(false);

  const refresh = useCallback(async () => {
    setLoading(true);
    try {
      const list = await api.listConversations();
      setConversations(list);
    } catch {
      // Backend connectivity status is surfaced centrally via /api/health
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const renameConversation = useCallback(async (id: string, title: string) => {
    const updated = await api.renameConversation(id, title);
    setConversations((prev) => prev.map((item) => (item.id === id ? updated : item)));
  }, []);

  const deleteConversation = useCallback(async (id: string) => {
    await api.deleteConversation(id);
    setConversations((prev) => prev.filter((item) => item.id !== id));
  }, []);

  return {
    conversations,
    loading,
    refresh,
    renameConversation,
    deleteConversation,
  };
}
