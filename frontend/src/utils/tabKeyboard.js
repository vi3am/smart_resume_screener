/**
 * Keyboard navigation helper for horizontal ARIA tablists (ArrowLeft/Right, Home/End).
 * Moves focus to the newly selected tab element by ID prefix when present in the DOM.
 */
export function handleHorizontalTabKeyDown(
  event,
  tabIds,
  currentId,
  onSelect,
  idPrefix = "",
) {
  if (!Array.isArray(tabIds) || tabIds.length === 0) return;

  const currentIndex = tabIds.indexOf(currentId);
  if (currentIndex === -1) return;

  let nextIndex;
  if (event.key === "ArrowRight") {
    nextIndex = (currentIndex + 1) % tabIds.length;
  } else if (event.key === "ArrowLeft") {
    nextIndex = (currentIndex - 1 + tabIds.length) % tabIds.length;
  } else if (event.key === "Home") {
    nextIndex = 0;
  } else if (event.key === "End") {
    nextIndex = tabIds.length - 1;
  } else {
    return;
  }

  event.preventDefault();
  const nextId = tabIds[nextIndex];
  onSelect(nextId);
  if (idPrefix && typeof document !== "undefined") {
    document.getElementById(`${idPrefix}${nextId}`)?.focus();
  }
}
