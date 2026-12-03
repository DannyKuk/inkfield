/** The nearest ancestor that scrolls up and down on its own, if it has something to scroll. */
function scroller(el: HTMLElement): HTMLElement | null {
  for (let node = el.parentElement; node && node !== document.body; node = node.parentElement) {
    const { overflowY } = getComputedStyle(node);
    if ((overflowY === "auto" || overflowY === "scroll") && node.scrollHeight > node.clientHeight) return node;
  }
  return null;
}

/**
 * Brings `el` into view inside its own scrolling box, and never moves the page. A box that also holds the 3D view
 * (the page's main area on a narrow screen) is left alone, so the model does not slide away.
 */
export function scrollWithin(el: HTMLElement): void {
  const box = scroller(el);
  if (!box || box.querySelector("[data-look]")) return;
  const top = el.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop;
  if (top < box.scrollTop) box.scrollTop = top;
  else if (top + el.offsetHeight > box.scrollTop + box.clientHeight) box.scrollTop = top + el.offsetHeight - box.clientHeight;
}
