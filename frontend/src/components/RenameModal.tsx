import { useState, type FormEvent } from "react";
import { Modal } from "./Modal";

interface RenameModalProps {
  initialTitle: string;
  onConfirm: (nextTitle: string) => void;
  onClose: () => void;
}

export function RenameModal({ initialTitle, onConfirm, onClose }: RenameModalProps) {
  const [title, setTitle] = useState(initialTitle);

  const handleSubmit = (event: FormEvent) => {
    event.preventDefault();
    const cleaned = title.trim();
    if (!cleaned) return;
    onConfirm(cleaned);
  };

  return (
    <Modal
      title="Rename conversation"
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>
            Cancel
          </button>
          <button
            type="submit"
            form="rename-conversation-form"
            className="btn btn-primary"
            disabled={!title.trim()}
          >
            Save
          </button>
        </>
      }
    >
      <form id="rename-conversation-form" onSubmit={handleSubmit}>
        <label htmlFor="conversation-title-input" className="sr-only">
          Conversation title
        </label>
        <input
          id="conversation-title-input"
          type="text"
          className="modal-input"
          value={title}
          maxLength={160}
          onChange={(e) => setTitle(e.target.value)}
          autoFocus
        />
      </form>
    </Modal>
  );
}
