import { LuChevronLeft, LuChevronRight } from "react-icons/lu";

function buildPageNumbers(currentPage, totalPages) {
  if (totalPages <= 7) {
    return Array.from({ length: totalPages }, (_, index) => index + 1);
  }
  const pages = new Set([1, totalPages, currentPage - 1, currentPage, currentPage + 1]);
  const sorted = Array.from(pages)
    .filter((p) => p >= 1 && p <= totalPages)
    .sort((a, b) => a - b);

  const items = [];
  for (let i = 0; i < sorted.length; i += 1) {
    if (i > 0 && sorted[i] - sorted[i - 1] > 1) {
      items.push("ellipsis");
    }
    items.push(sorted[i]);
  }
  return items;
}

/**
 * Canonical semantic pagination per Component Gallery:
 * <nav aria-label="..."><ul>...</ul></nav> with aria-current="page" and tabular-nums range.
 */
export default function Pagination({
  currentPage = 1,
  totalItems = 0,
  pageSize = 25,
  pageSizeOptions = [25, 50, 100],
  onPageChange,
  onPageSizeChange,
  ariaLabel = "Pagination",
  itemLabel = "results",
  className = "",
}) {
  const totalPages = Math.max(1, Math.ceil(totalItems / pageSize));
  const safePage = Math.min(Math.max(1, currentPage), totalPages);
  const startItem = totalItems === 0 ? 0 : (safePage - 1) * pageSize + 1;
  const endItem = Math.min(totalItems, safePage * pageSize);
  const pageItems = buildPageNumbers(safePage, totalPages);

  if (totalItems === 0) return null;

  return (
    <div
      className={`flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-3 border-t border-line text-xs text-ink-muted ${className}`}
    >
      <div className="flex flex-wrap items-center gap-3">
        <span className="tabular-nums">
          Showing <strong className="font-semibold text-ink">{startItem}–{endItem}</strong> of{" "}
          <strong className="font-semibold text-ink">{totalItems}</strong> {itemLabel}
        </span>

        {onPageSizeChange && pageSizeOptions.length > 1 && (
          <label className="inline-flex items-center gap-1.5">
            <span className="text-ink-muted">Rows</span>
            <select
              value={pageSize}
              onChange={(event) => onPageSizeChange(Number(event.target.value))}
              aria-label="Rows per page"
              className="h-8 rounded-lg border border-line bg-surface px-2 text-xs font-medium text-ink tabular-nums focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ink/20"
            >
              {pageSizeOptions.map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </select>
          </label>
        )}
      </div>

      {totalPages > 1 && (
        <nav aria-label={ariaLabel}>
          <ul className="inline-flex items-center gap-1">
            <li>
              <button
                type="button"
                disabled={safePage <= 1}
                onClick={() => onPageChange?.(safePage - 1)}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2.5 text-xs font-medium text-ink transition-colors hover:bg-surface-subtle active:scale-[0.97] disabled:opacity-45 disabled:cursor-not-allowed"
              >
                <LuChevronLeft className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Previous</span>
              </button>
            </li>

            {pageItems.map((item, idx) =>
              item === "ellipsis" ? (
                <li key={`ellipsis-${idx}`} aria-hidden="true" className="px-1.5 text-ink-muted select-none">
                  …
                </li>
              ) : (
                <li key={item}>
                  {item === safePage ? (
                    <span
                      aria-current="page"
                      className="inline-flex h-8 min-w-8 items-center justify-center rounded-lg bg-ink px-2 text-xs font-semibold text-white tabular-nums"
                    >
                      {item}
                    </span>
                  ) : (
                    <button
                      type="button"
                      onClick={() => onPageChange?.(item)}
                      className="inline-flex h-8 min-w-8 items-center justify-center rounded-lg border border-line bg-surface px-2 text-xs font-medium text-ink tabular-nums transition-colors hover:bg-surface-subtle active:scale-[0.97]"
                    >
                      {item}
                    </button>
                  )}
                </li>
              ),
            )}

            <li>
              <button
                type="button"
                disabled={safePage >= totalPages}
                onClick={() => onPageChange?.(safePage + 1)}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-line bg-surface px-2.5 text-xs font-medium text-ink transition-colors hover:bg-surface-subtle active:scale-[0.97] disabled:opacity-45 disabled:cursor-not-allowed"
              >
                <span>Next</span>
                <LuChevronRight className="h-3.5 w-3.5" aria-hidden="true" />
              </button>
            </li>
          </ul>
        </nav>
      )}
    </div>
  );
}
