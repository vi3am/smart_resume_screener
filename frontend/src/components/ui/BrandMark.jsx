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
      className={`inline-flex items-center justify-center bg-[#0B2B26] text-white shadow-xs ring-1 ring-inset ring-white/15 shrink-0 ${dimensions} ${className}`.trim()}
      aria-hidden="true"
    >
      <svg
        viewBox="0 0 24 24"
        fill="none"
        className={svgSize}
        xmlns="http://www.w3.org/2000/svg"
      >
        <path
          d="M11.25 4.5C7.24594 4.5 4 7.74594 4 11.75C4 15.7541 7.24594 19 11.25 19V4.5Z"
          fill="#DAF1DE"
        />
        <path
          d="M13.75 6.5C17.2018 6.5 20 9.29822 20 12.75C20 16.2018 17.2018 19 13.75 19V6.5Z"
          fill="#8EB69B"
        />
      </svg>
    </span>
  );
}
