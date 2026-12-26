import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import type { DocumentItem } from "../types/api";

export function useDocuments() {
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadingFileName, setUploadingFileName] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const res = await api.listDocuments();
      setDocuments(res.documents);
    } catch {
      // Backend connectivity status is surfaced centrally via /api/health
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  const upload = useCallback(
    async (file: File) => {
      setUploading(true);
      setUploadProgress(0);
      setUploadingFileName(file.name);
      setError(null);
      try {
        await api.uploadDocument(file, (percent) => {
          setUploadProgress(percent);
        });
        await refresh();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Document upload failed.");
        await refresh();
      } finally {
        setUploading(false);
        setUploadProgress(0);
        setUploadingFileName(null);
      }
    },
    [refresh],
  );

  const remove = useCallback(async (id: string) => {
    setError(null);
    try {
      await api.deleteDocument(id);
      setDocuments((prev) => prev.filter((doc) => doc.id !== id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete document.");
    }
  }, []);

  return {
    documents,
    uploading,
    uploadProgress,
    uploadingFileName,
    error,
    setError,
    refresh,
    upload,
    remove,
  };
}
