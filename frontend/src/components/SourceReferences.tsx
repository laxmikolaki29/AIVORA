import { useState } from "react";
import { ChevronDown, ChevronUp, FileText } from "lucide-react";
import type { Citation } from "../types/api";

interface SourceReferencesProps {
  citations: Citation[];
}

export function SourceReferences({ citations }: SourceReferencesProps) {
  const [expanded, setExpanded] = useState(false);

  if (citations.length === 0) return null;

  return (
    <div className="sources-wrap">
      <button
        type="button"
        className="sources-toggle"
        onClick={() => setExpanded((prev) => !prev)}
        aria-expanded={expanded}
      >
        <FileText size={13} />
        <span>
          {citations.length} {citations.length === 1 ? "source" : "sources"}
        </span>
        {expanded ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
      </button>

      {expanded && (
        <div className="sources-list" role="region" aria-label="Source references">
          {citations.map((cite, idx) => (
            <div key={`${cite.document_id}-${cite.chunk_index}-${idx}`} className="source-card">
              <div className="source-card-header">
                <span className="source-card-name" title={cite.filename}>
                  {cite.page_number !== null
                    ? `${cite.filename} — Page ${cite.page_number}.`
                    : cite.filename}
                </span>
                <span className="source-card-score">{cite.score.toFixed(2)}</span>
              </div>
              <div className="source-card-excerpt">{cite.excerpt}</div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
