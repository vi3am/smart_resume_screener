export default function BrandMark({ size = "md", className = "" }) {
  const dimensions = {
    sm: "h-7 w-7 rounded-xl",
    md: "h-9 w-9 rounded-xl",
    lg: "h-11 w-11 rounded-2xl",
  }[size] ?? "h-9 w-9 rounded-xl";

  const svgSize = {
    sm: "h-4 w-4",
    md: "h-5 w-5",
    lg: "h-6 w-6",
  }[size] ?? "h-5 w-5";

  return (
    <span
      className={`inline-flex items-center justify-center bg-[#111111] text-white shadow-xs ring-1 ring-inset ring-white/10 shrink-0 ${dimensions} ${className}`.trim()}
      aria-hidden="true"
    >
      <svg
        viewBox="0 0 16 18"
        fill="currentColor"
        className={svgSize}
        xmlns="http://www.w3.org/2000/svg"
      >
        <path d="M1 2h14v2.6H1zm0 5.7h10v2.6H1zm0 5.7h14v2.6H1z" />
      </svg>
    </span>
  );
}
