export interface HealthStatus {
  status: string;
  app_name: string;
  environment: string;
  database_connected: boolean;
  gemini_configured: boolean;
  gemini_embeddings_configured: boolean;
  supabase_configured: boolean;
  gemini_model_configured: boolean;
  embedding_model_configured: boolean;
  embedding_dimensions: number;
  missing_env_vars: string[];
}

export interface Citation {
  document_id: string;
  filename: string;
  file_type: string;
  chunk_index: number;
  page_number: number | null;
  score: number;
  excerpt: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  rag_used: boolean;
  citations: Citation[];
  model_used: string | null;
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ConversationDetail {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  messages: Message[];
}

export interface DocumentItem {
  id: string;
  filename: string;
  file_type: string;
  file_size_bytes: number;
  status: "pending" | "processing" | "indexed" | "failed" | string;
  chunk_count: number;
  page_count: number | null;
  error_message: string | null;
  vector_namespace: string;
  created_at: string;
  updated_at: string;
}

export interface DocumentListResponse {
  documents: DocumentItem[];
  total: number;
}

export interface ApiErrorShape {
  error?: {
    code?: string;
    message?: string;
  };
}
