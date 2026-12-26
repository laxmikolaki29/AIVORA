import type {
  ApiErrorShape,
  Citation,
  ConversationDetail,
  ConversationSummary,
  DocumentItem,
  DocumentListResponse,
  HealthStatus,
  Message,
} from "../types/api";

const fallbackBase = window.location.hostname === "localhost" ? "" : "https://vercel.app";
const API_BASE = ((import.meta.env.VITE_API_BASE_URL || fallbackBase).replace(/\/+$/, "")) + "/api";

async function parseJsonOrThrow<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body = (await response.json()) as ApiErrorShape;
      if (body?.error?.message) {
        message = body.error.message;
      }
    } catch {
      // Fallback to HTTP status message
    }
    throw new Error(message);
  }
  return (await response.json()) as T;
}

export const api = {
  async getHealth(): Promise<HealthStatus> {
    const res = await fetch(`${API_BASE}/health`);
    return parseJsonOrThrow<HealthStatus>(res);
  },

  async listConversations(): Promise<ConversationSummary[]> {
    const res = await fetch(`${API_BASE}/conversations`);
    return parseJsonOrThrow<ConversationSummary[]>(res);
  },

  async createConversation(title?: string): Promise<ConversationSummary> {
    const res = await fetch(`${API_BASE}/conversations`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title: title ?? null }),
    });
    return parseJsonOrThrow<ConversationSummary>(res);
  },

  async getConversation(id: string): Promise<ConversationDetail> {
    const res = await fetch(`${API_BASE}/conversations/${encodeURIComponent(id)}`);
    return parseJsonOrThrow<ConversationDetail>(res);
  },

  async renameConversation(id: string, title: string): Promise<ConversationSummary> {
    const res = await fetch(`${API_BASE}/conversations/${encodeURIComponent(id)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ title }),
    });
    return parseJsonOrThrow<ConversationSummary>(res);
  },

  async deleteConversation(id: string): Promise<void> {
    const res = await fetch(`${API_BASE}/conversations/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
    if (!res.ok) {
      await parseJsonOrThrow<never>(res);
    }
  },

  async listDocuments(): Promise<DocumentListResponse> {
    const res = await fetch(`${API_BASE}/documents`);
    return parseJsonOrThrow<DocumentListResponse>(res);
  },

  uploadDocument(
    file: File,
    onProgress?: (percent: number) => void,
  ): Promise<DocumentItem> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      const formData = new FormData();
      formData.append("file", file);

      xhr.open("POST", `${API_BASE}/documents/upload`);

      xhr.upload.addEventListener("progress", (event) => {
        if (event.lengthComputable && onProgress) {
          onProgress(Math.round((event.loaded / event.total) * 100));
        }
      });

      xhr.addEventListener("load", () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          try {
            resolve(JSON.parse(xhr.responseText) as DocumentItem);
          } catch {
            reject(new Error("Invalid response received from server."));
          }
          return;
        }
        let message = `Upload failed (${xhr.status})`;
        try {
          const body = JSON.parse(xhr.responseText) as ApiErrorShape;
          if (body?.error?.message) {
            message = body.error.message;
          }
        } catch {
          // Keep default error message
        }
        reject(new Error(message));
      });

      xhr.addEventListener("error", () => {
        reject(new Error("Network error while uploading document. Ensure backend is running."));
      });

      xhr.send(formData);
    });
  },

  async deleteDocument(id: string): Promise<void> {
    const res = await fetch(`${API_BASE}/documents/${encodeURIComponent(id)}`, {
      method: "DELETE",
    });
    if (!res.ok) {
      await parseJsonOrThrow<never>(res);
    }
  },

  async streamChat(
    payload: {
      conversation_id: string | null;
      message: string;
      use_rag: boolean;
      document_ids?: string[];
    },
    handlers: {
      onMeta: (data: {
        conversation_id: string;
        conversation_title: string;
        user_message: Message;
      }) => void;
      onCitations: (citations: Citation[]) => void;
      onToken: (delta: string) => void;
      onDone: (data: {
        conversation_id: string;
        conversation_title: string;
        assistant_message: Message;
        rag_used: boolean;
      }) => void;
      onError: (message: string) => void;
    },
    signal: AbortSignal,
  ): Promise<void> {
    const res = await fetch(`${API_BASE}/chat/stream`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal,
    });

    if (!res.ok || !res.body) {
      let message = `Chat request failed (${res.status})`;
      try {
        const err = (await res.json()) as ApiErrorShape;
        if (err?.error?.message) {
          message = err.error.message;
        }
      } catch {
        // Ignore parse failures
      }
      handlers.onError(message);
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });

      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() ?? "";

      for (const block of blocks) {
        if (!block.trim()) continue;
        let eventName = "message";
        let dataLine = "";
        for (const line of block.split("\n")) {
          if (line.startsWith("event:")) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith("data:")) {
            dataLine += line.slice(5).trim();
          }
        }
        if (!dataLine) continue;
        const parsed = JSON.parse(dataLine);

        if (eventName === "meta") {
          handlers.onMeta(parsed);
        } else if (eventName === "citations") {
          handlers.onCitations(parsed.citations ?? []);
        } else if (eventName === "token") {
          handlers.onToken(parsed.delta ?? "");
        } else if (eventName === "done") {
          handlers.onDone(parsed);
        } else if (eventName === "error") {
          handlers.onError(parsed.message ?? "Streaming error occurred.");
        }
      }
    }
  },
};
