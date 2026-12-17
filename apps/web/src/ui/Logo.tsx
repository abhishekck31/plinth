export function Logo({ size = 22 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="7" fill="#18232e" />
      <path d="M7 22h18v3H7zM10 9h12v11H10z" fill="#eef1f2" />
      <path d="M10 20h12v2H10z" fill="#e9b824" />
    </svg>
  );
}

export function Wordmark() {
  return (
    <span className="wordmark">
      <Logo />
      <span>plinth</span>
    </span>
  );
}
