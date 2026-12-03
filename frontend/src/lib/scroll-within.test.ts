import { afterEach, expect, test, vi } from "vitest";
import { scrollWithin } from "./scroll-within";

afterEach(() => {
  document.body.innerHTML = "";
  vi.restoreAllMocks();
});

// jsdom has no layout: give the box and the item sizes by hand.
function setup(holdsViewer = false) {
  document.body.innerHTML = `<div id="box" style="overflow-y:auto">${holdsViewer ? '<div data-look="ink"></div>' : ""}<button id="item"></button></div>`;
  const box = document.getElementById("box")!;
  const item = document.getElementById("item")!;
  Object.defineProperty(box, "scrollHeight", { value: 500 });
  Object.defineProperty(box, "clientHeight", { value: 100 });
  Object.defineProperty(item, "offsetHeight", { value: 30 });
  box.getBoundingClientRect = () => ({ top: 0 }) as DOMRect;
  return { box, item };
}

test("an item below the visible part scrolls the box just far enough, and never the page", () => {
  const page = vi.spyOn(window, "scrollTo").mockImplementation(() => {});
  const { box, item } = setup();
  item.getBoundingClientRect = () => ({ top: 300 }) as DOMRect;
  scrollWithin(item);
  expect(box.scrollTop).toBe(300 + 30 - 100);
  expect(page).not.toHaveBeenCalled();
});

test("an item above the visible part scrolls up to it", () => {
  const { box, item } = setup();
  box.scrollTop = 200;
  item.getBoundingClientRect = () => ({ top: -150 }) as DOMRect; // 50 from the box's top
  scrollWithin(item);
  expect(box.scrollTop).toBe(50);
});

test("an item already in view leaves the box alone", () => {
  const { box, item } = setup();
  item.getBoundingClientRect = () => ({ top: 20 }) as DOMRect;
  scrollWithin(item);
  expect(box.scrollTop).toBe(0);
});

test("a box that also holds the 3D view is left alone, so the model does not slide away", () => {
  const { box, item } = setup(true);
  item.getBoundingClientRect = () => ({ top: 300 }) as DOMRect;
  scrollWithin(item);
  expect(box.scrollTop).toBe(0);
});
