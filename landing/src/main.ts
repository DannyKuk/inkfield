import "./style.css";
import { mountReplay } from "./replay/index.ts";

const root = document.getElementById("replay-root");
if (root) mountReplay(root);

const header = document.querySelector<HTMLElement>(".site-header");
if (header) {
  const setHeight = () =>
    document.documentElement.style.setProperty("--header-h", `${header.offsetHeight}px`);
  new ResizeObserver(setHeight).observe(header);
  setHeight();
}

// The logo scrolls to the top without leaving a #fragment in the address bar.
document.querySelector<HTMLAnchorElement>(".brand")?.addEventListener("click", (e) => {
  e.preventDefault();
  window.scrollTo({ top: 0 });
  history.replaceState(null, "", location.pathname + location.search);
});
