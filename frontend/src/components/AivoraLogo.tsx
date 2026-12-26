interface AivoraLogoProps {
  size?: number;
}

/**
 * Minimal geometric brand mark for AIVORA.
 * Uses current theme accent with clean neutral contrast.
 */
export function AivoraLogo({ size = 32 }: AivoraLogoProps) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
      style={{ flexShrink: 0, display: "block" }}
    >
      <rect width="40" height="40" rx="11" fill="var(--accent-soft)" />
      <rect
        x="0.75"
        y="0.75"
        width="38.5"
        height="38.5"
        rx="10.25"
        stroke="var(--accent-border)"
        strokeWidth="1.5"
      />
      <path
        d="M20 9.5L29.5 29.5H25.2L23.2 25.1H16.8L14.8 29.5H10.5L20 9.5ZM18.45 21.6H21.55L20 17.85L18.45 21.6Z"
        fill="var(--accent)"
      />
      <circle cx="20" cy="10.5" r="2.1" fill="var(--accent)" />
    </svg>
  );
}
