import { lazy, Suspense, useState } from "react";
import { Check, Copy } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

const CodeBlockViewer = lazy(() => import("./CodeBlockViewer"));

interface MarkdownMessageProps {
  content: string;
  theme: "dark" | "light";
}

function CodeBlock({
  language,
  code,
  theme,
}: {
  language: string;
  code: string;
  theme: "dark" | "light";
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard may be unavailable in restricted contexts
    }
  };

  return (
    <div className="code-block">
      <div className="code-block-header">
        <span className="code-block-lang">{language || "text"}</span>
        <button
          type="button"
          className={`message-action-btn ${copied ? "copied" : ""}`}
          onClick={() => void handleCopy()}
          aria-label="Copy code"
        >
          {copied ? <Check size={13} /> : <Copy size={13} />}
          <span>{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>
      <Suspense
        fallback={
          <pre style={{ padding: "12px 14px", overflowX: "auto" }}>
            <code>{code}</code>
          </pre>
        }
      >
        <CodeBlockViewer language={language} code={code} theme={theme} />
      </Suspense>
    </div>
  );
}

export function MarkdownMessage({ content, theme }: MarkdownMessageProps) {
  return (
    <div className="markdown-body">
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          code({ className, children, ...props }) {
            const match = /language-(\w+)/.exec(className ?? "");
            const raw = String(children).replace(/\n$/, "");
            if (match || raw.includes("\n")) {
              return <CodeBlock language={match?.[1] ?? "text"} code={raw} theme={theme} />;
            }
            return (
              <code className="inline-code" {...props}>
                {children}
              </code>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
