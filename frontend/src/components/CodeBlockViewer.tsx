import { Prism as SyntaxHighlighter } from "react-syntax-highlighter";
import { oneDark, oneLight } from "react-syntax-highlighter/dist/esm/styles/prism";

interface CodeBlockViewerProps {
  language: string;
  code: string;
  theme: "dark" | "light";
}

export default function CodeBlockViewer({ language, code, theme }: CodeBlockViewerProps) {
  return (
    <SyntaxHighlighter
      style={theme === "dark" ? oneDark : oneLight}
      language={language || "text"}
      PreTag="div"
      customStyle={{
        margin: 0,
        padding: "13px 15px",
        background: theme === "dark" ? "#101216" : "#f7f8fb",
      }}
    >
      {code}
    </SyntaxHighlighter>
  );
}
