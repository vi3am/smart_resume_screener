export default function Skeleton({ className = "h-4 w-full", label }) {
  if (label) {
    return (
      <div role="status" aria-live="polite" className="inline-block w-full">
        <div
          className={`rounded-md bg-surface-subtle animate-pulse motion-reduce:animate-none ${className}`.trim()}
          aria-hidden="true"
        />
        <span className="sr-only">{label}</span>
      </div>
    );
  }

  return (
    <div
      className={`rounded-md bg-surface-subtle animate-pulse motion-reduce:animate-none ${className}`.trim()}
      aria-hidden="true"
    />
  );
}
