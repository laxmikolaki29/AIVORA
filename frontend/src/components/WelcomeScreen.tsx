import { Compass, FileSearch, Lightbulb, Sparkles } from "lucide-react";
import { AivoraLogo } from "./AivoraLogo";

interface WelcomeScreenProps {
  onSelectPrompt: (prompt: string) => void;
}

const SUGGESTED_PROMPTS = [
  {
    icon: FileSearch,
    title: "Explore my documents",
    description: "Summarize key takeaways from my uploaded files.",
    prompt: "Summarize the key takeaways and action items from my uploaded documents.",
  },
  {
    icon: Lightbulb,
    title: "Brainstorm ideas",
    description: "Structure a clear plan for a new project or goal.",
    prompt: "Help me brainstorm and structure a practical 30-day learning plan for FastAPI and RAG.",
  },
  {
    icon: Compass,
    title: "Explain clearly",
    description: "Break down a technical concept step by step.",
    prompt: "Explain how semantic retrieval with embeddings and Supabase pgvector works in simple terms.",
  },
  {
    icon: Sparkles,
    title: "Draft & refine",
    description: "Write a concise summary or improve existing text.",
    prompt: "Draft a concise executive summary template for a technical architecture review.",
  },
];

export function WelcomeScreen({ onSelectPrompt }: WelcomeScreenProps) {
  return (
    <section className="welcome-screen" aria-label="Welcome">
      <AivoraLogo size={54} />
      <h1 className="welcome-heading">Hello! I&apos;m Aivora.</h1>
      <p className="welcome-subtitle">
        Your personal AI assistant. Ask questions, explore ideas, or upload documents to
        unlock your personal knowledge base.
      </p>

      <div className="starter-grid">
        {SUGGESTED_PROMPTS.map(({ icon: Icon, title, description, prompt }) => (
          <button
            key={title}
            type="button"
            className="starter-card"
            onClick={() => onSelectPrompt(prompt)}
          >
            <Icon size={18} className="starter-icon" />
            <div>
              <div className="starter-title">{title}</div>
              <div className="starter-desc">{description}</div>
            </div>
          </button>
        ))}
      </div>
    </section>
  );
}
