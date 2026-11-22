import BrandMark from "../ui/BrandMark.jsx";

export default function FullPageLoader({ label = "Restoring your workspace session..." }) {
  return (
    <div
      className="min-h-dvh bg-canvas flex flex-col items-center justify-center px-6"
      role="status"
      aria-live="polite"
    >
      <div className="surface-card-elevated px-6 py-5 flex items-center gap-4 max-w-sm w-full">
        <BrandMark size="md" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-ink">Smart Resume Screener</p>
          <p className="text-xs text-ink-muted mt-0.5 truncate">{label}</p>
        </div>
        <span
          className="h-4 w-4 rounded-full border-2 border-line-strong border-t-brand animate-spin shrink-0"
          aria-hidden="true"
        />
      </div>
    </div>
  );
}
