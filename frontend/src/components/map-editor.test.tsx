import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { ApiError, type LayoutCheck, type LeftOutInk, type RuleResult } from "@/lib/api";
import type { Draft } from "@/lib/editor";
import type { Layout } from "@/lib/layout";
import { MapEditor } from "./map-editor";

const layout: Layout = {
  version: 1,
  size_m: [80, 60],
  walls: [{ a: [10, 10], b: [30, 10] }],
  covers: [{ points: [[20, 15], [24, 15], [24, 19], [20, 19]], height: "low" }],
  markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
};

// The canvas shows -2..82 by -2..62 m across 840 x 640 px: 10 px per metre.
const RECT = { left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}) };
const px = (m: number) => (m + 2) * 10;
const canvas = () => screen.getByTestId("map-editor-canvas");
const pointer = (type: "pointerDown" | "pointerMove" | "pointerUp", x: number, y: number, init: object = {}) =>
  fireEvent[type](canvas(), { clientX: px(x), clientY: px(y), button: 0, pointerId: 1, ...init });
const tap = (x: number, y: number) => {
  pointer("pointerDown", x, y);
  pointer("pointerUp", x, y);
};
const client = (type: "pointerDown" | "pointerMove" | "pointerUp" | "pointerCancel", x: number, y: number, init: object = {}) =>
  fireEvent[type](canvas(), { clientX: x, clientY: y, button: 0, pointerId: 1, ...init });
const view = () => (canvas().getAttribute("viewBox") ?? "").split(" ").map(Number);
const zoomIn = (times: number) => {
  for (let i = 0; i < times; i++) fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
};
const kinds = (name: string) => document.querySelectorAll(`[data-kind="${name}"]`);

beforeEach(() => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(RECT);
});

afterEach(() => vi.unstubAllGlobals());

// jsdom loads no pictures: a stand-in `Image` that answers at once.
function picturesLoad(ok: boolean) {
  class FakeImage {
    onload: (() => void) | null = null;
    onerror: (() => void) | null = null;
    set src(_: string) {
      queueMicrotask(() => (ok ? this.onload : this.onerror)?.());
    }
  }
  vi.stubGlobal("Image", FakeImage);
}

test("has the seven tools, Select first and chosen, and a Full / Low choice between Cover and the markers", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  const names = (group: string) =>
    within(screen.getByRole("group", { name: group })).getAllByRole("button").map((b) => b.getAttribute("aria-label"));
  expect(names("Tools")).toEqual(["Select", "Wall", "Cover"]);
  expect(names("Height")).toEqual(["Full", "Low"]);
  expect(names("Markers and erase")).toEqual(["Spawn A", "Spawn B", "Objective X", "Erase"]);
  // The tool bar reads in that order, so the keyboard does too.
  const order = within(screen.getByRole("toolbar")).getAllByRole("button").map((b) => b.getAttribute("aria-label"));
  expect(order.slice(0, 9)).toEqual(["Select", "Wall", "Cover", "Full", "Low", "Spawn A", "Spawn B", "Objective X", "Erase"]);
  // The key chips are left out of the names.
  expect(screen.getByRole("button", { name: "Wall" })).toHaveTextContent("WallW");
  for (const name of ["Cover", "Spawn A", "Spawn B", "Objective X"]) {
    expect(screen.getByRole("button", { name })).toBeInTheDocument();
  }
  expect(screen.getByRole("button", { name: "Select" })).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  expect(screen.getByRole("button", { name: "Wall" })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("button", { name: "Select" })).toHaveAttribute("aria-pressed", "false");
});

test("draws the map being edited", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  expect(canvas()).toHaveAttribute("viewBox", "-2 -2 84 64");
  expect(kinds("wall")).toHaveLength(1);
  expect(kinds("cover-low")).toHaveLength(1);
  expect(screen.getByRole("img", { name: "Objective X" })).toBeInTheDocument();
});

test("status line: cursor in metres, snap size, map size", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  const status = screen.getByTestId("editor-status");
  expect(status).toHaveTextContent("Cursor off the map");
  expect(status).toHaveTextContent("snap 0.5 m");
  expect(status).toHaveTextContent("Map 80 × 60 m");
  pointer("pointerMove", 12.4, 8);
  expect(status).toHaveTextContent("12.4 m, 8.0 m");
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  pointer("pointerMove", 40.3, 20.2); // the cursor itself, not the snapped point
  expect(status).toHaveTextContent("40.3 m, 20.2 m");
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  pointer("pointerMove", 40.3, 20.2);
  expect(status).toHaveTextContent("40.3 m, 20.2 m");
  pointer("pointerMove", -1, 5); // in the margin, off the map
  expect(status).toHaveTextContent("Cursor off the map");
});

test("the Wall tool adds a wall with two clicks", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  expect(kinds("wall")).toHaveLength(1);
  tap(60, 40);
  expect(kinds("wall")).toHaveLength(2);
});

test("the A tool with A on the map moves it, in one undo step; a bad spot is refused with the reason", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  const spawnA = () => screen.getByRole("img", { name: "Spawn A" }).querySelector("circle");
  fireEvent.click(screen.getByRole("button", { name: "Spawn A" }));
  tap(15, 10); // on the wall
  expect(screen.getByRole("status")).toHaveTextContent("A can't stand inside a wall.");
  expect(spawnA()).toHaveAttribute("cx", "18");
  tap(60, 40);
  expect(spawnA()).toHaveAttribute("cx", "60");
  fireEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(spawnA()).toHaveAttribute("cx", "18");
  fireEvent.click(screen.getByRole("button", { name: "Undo" }));
  expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  tap(18, 26);
  expect(screen.queryByRole("img", { name: "Spawn A" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Spawn A" }));
  tap(60, 40);
  expect(spawnA()).toHaveAttribute("cx", "60");
});

test("Erase removes what is under the cursor", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  tap(20, 10);
  expect(kinds("wall")).toHaveLength(0);
});

test("Select drags a marker in one step", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  pointer("pointerDown", 18, 26);
  pointer("pointerMove", 25, 26);
  pointer("pointerUp", 25, 26);
  expect(screen.getByRole("img", { name: "Spawn A" }).querySelector("circle")).toHaveAttribute("cx", "25");
});

test("an empty map says how to start", () => {
  render(<MapEditor layout={{ ...layout, walls: [], covers: [] }} onCancel={() => {}} />);
  expect(screen.getByText("Pick a tool and click on the map to start.")).toBeInTheDocument();
});

test("zoom buttons and the wheel change the zoom, and the box follows", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  const reset = screen.getByRole("button", { name: "Zoom to fit the whole map" });
  expect(reset).toHaveTextContent("100%");
  expect(screen.getByRole("button", { name: "Zoom out" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Zoom in" }));
  expect(reset).toHaveTextContent("125%");
  expect(canvas().getAttribute("viewBox")).toMatch(/ 67\.2 51\.2$/); // 84 x 64 m seen at 125%
  fireEvent.wheel(canvas(), { deltaY: -400, clientX: 420, clientY: 320 });
  expect(Number.parseInt(reset.textContent ?? "", 10)).toBeGreaterThan(125);
  fireEvent.click(reset);
  expect(reset).toHaveTextContent("100%");
});

const spaceDrag = (from: [number, number], to: [number, number]) => {
  fireEvent.keyDown(window, { code: "Space" });
  client("pointerDown", ...from);
  client("pointerMove", ...to);
  client("pointerUp", ...to);
  fireEvent.keyUp(window, { code: "Space" });
};

test("pan: Space and drag moves the window when zoomed in and draws nothing", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  zoomIn(2);
  const before = view();
  spaceDrag([100, 100], [50, 50]);
  const after = view();
  expect(after[0]).toBeGreaterThan(before[0]);
  expect(after[1]).toBeGreaterThan(before[1]);
  expect(kinds("wall")).toHaveLength(1);
});

test("pan: a drag far past the edge stays within the map and its margin, zoomed or not", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  spaceDrag([100, 100], [-5000, -5000]);
  expect(canvas()).toHaveAttribute("viewBox", "-2 -2 84 64"); // 100%: nothing to move
  zoomIn(3);
  const [, , w, h] = view();
  for (const [to, expected] of [
    [[-5000, -5000], [82 - w, 62 - h]],
    [[5000, 5000], [-2, -2]],
  ] as const) {
    spaceDrag([100, 100], [...to]);
    expect(view()[0]).toBeCloseTo(expected[0]);
    expect(view()[1]).toBeCloseTo(expected[1]);
  }
});

test("pan: middle-button drag, and Select on empty ground, are held inside as well", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  zoomIn(3);
  const [, , w, h] = view();
  client("pointerDown", 100, 100, { button: 1 });
  client("pointerMove", -5000, -5000);
  client("pointerUp", -5000, -5000);
  expect(view()[0]).toBeCloseTo(82 - w);
  expect(view()[1]).toBeCloseTo(62 - h);
  client("pointerDown", 400, 300); // Select, nothing under it at this zoom
  client("pointerMove", 5400, 5300);
  client("pointerUp", 5400, 5300);
  expect(view()[0]).toBeCloseTo(-2);
  expect(view()[1]).toBeCloseTo(-2);
});

test("Space over the map does not scroll the page, off it or when typing it is left alone", () => {
  render(
    <>
      <MapEditor layout={layout} onCancel={() => {}} />
      <input aria-label="note" />
    </>,
  );
  expect(fireEvent.keyDown(window, { code: "Space" })).toBe(true); // pointer not over the map
  fireEvent.keyUp(window, { code: "Space" });
  pointer("pointerMove", 20, 20);
  expect(fireEvent.keyDown(window, { code: "Space" })).toBe(false);
  expect(fireEvent.keyUp(window, { code: "Space" })).toBe(false); // so a focused button is not pressed
  expect(fireEvent.keyDown(screen.getByLabelText("note"), { code: "Space" })).toBe(true);
  fireEvent.keyUp(screen.getByLabelText("note"), { code: "Space" });
  expect(fireEvent.keyUp(window, { code: "Space" })).toBe(true);
});

test("Space does not stay held when the window loses focus or is hidden", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  zoomIn(2);
  const wallsAfter = (leave: () => void) => {
    fireEvent.contextMenu(canvas()); // end the chain of the round before
    fireEvent.keyDown(window, { code: "Space" });
    leave();
    const before = view();
    client("pointerDown", 300, 300);
    client("pointerUp", 300, 300);
    expect(view()).toEqual(before); // no pan
    client("pointerDown", 400, 300);
    client("pointerUp", 400, 300);
    return kinds("wall").length;
  };
  expect(wallsAfter(() => fireEvent.blur(window))).toBe(2); // the two clicks drew a wall
  const hidden = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
  expect(wallsAfter(() => fireEvent(document, new Event("visibilitychange")))).toBe(3);
  hidden.mockRestore();
});

test("zoomed in, the status line and a click land on the right metres", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  zoomIn(1); // 125% around the middle: 6.4, 4.4 at 12.5 px per metre
  expect(canvas()).toHaveAttribute("viewBox", expect.stringMatching(/^6\.39\d* 4\.39\d* 67\.2 51\.2$/));
  client("pointerMove", 170, 170);
  expect(screen.getByTestId("editor-status")).toHaveTextContent("20.0 m, 18.0 m");
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  client("pointerDown", 470, 307.5); // the X marker at 44, 29 on the map
  client("pointerUp", 470, 307.5);
  expect(screen.queryByRole("img", { name: "Objective X" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Objective X" }));
  client("pointerDown", 100, 100); // 14.4, 12.4 snaps to 14.5, 12.5: its square starts a radius to the left
  client("pointerUp", 100, 100);
  expect(screen.getByRole("img", { name: "Objective X" }).querySelector("rect")).toHaveAttribute("x", expect.stringMatching(/^13\.1/));
});

test("after a pan, the status line and a click land on the right metres", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  zoomIn(1);
  spaceDrag([100, 100], [50, 50]); // 50 px at 12.5 px per metre: the window moves 4 m right and down
  expect(view()[0]).toBeCloseTo(10.4);
  expect(view()[1]).toBeCloseTo(8.4);
  client("pointerMove", 170, 170);
  expect(screen.getByTestId("editor-status")).toHaveTextContent("24.0 m, 22.0 m");
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  client("pointerDown", 170, 170);
  client("pointerUp", 170, 170);
  client("pointerDown", 230, 170); // 28.8 m snaps to 29
  client("pointerUp", 230, 170);
  const added = kinds("wall")[1];
  expect([added.getAttribute("x1"), added.getAttribute("y1"), added.getAttribute("x2"), added.getAttribute("y2")]).toEqual(["24", "22", "29", "22"]);
});

test("a cancelled pointer drops the drag instead of committing it", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  const spawnA = () => screen.getByRole("img", { name: "Spawn A" }).querySelector("circle");
  pointer("pointerDown", 18, 26);
  pointer("pointerMove", 25, 26);
  expect(spawnA()).toHaveAttribute("cx", "25"); // the preview follows
  fireEvent.pointerCancel(canvas(), { clientX: px(25), clientY: px(26), pointerId: 1 });
  expect(spawnA()).toHaveAttribute("cx", "18");
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByText("Discard your changes?")).not.toBeInTheDocument(); // nothing was edited
});

test("the border is on a wrapper, so the svg box is what the viewBox maps onto", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  expect(canvas()).not.toHaveClass("border");
  expect(canvas().parentElement).toHaveClass("border");
});

test("Cancel with no edits leaves at once", () => {
  const onCancel = vi.fn();
  render(<MapEditor layout={layout} onCancel={onCancel} />);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(onCancel).toHaveBeenCalledOnce();
  expect(screen.queryByText("Discard your changes?")).not.toBeInTheDocument();
});

test("Cancel with unsaved edits asks first; Keep editing stays, Discard leaves", () => {
  const onCancel = vi.fn();
  render(<MapEditor layout={layout} onCancel={onCancel} />);
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  tap(60, 40);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByText("Discard your changes?")).toBeInTheDocument();
  expect(onCancel).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  expect(onCancel).not.toHaveBeenCalled();
  expect(kinds("wall")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(onCancel).toHaveBeenCalledOnce();
});

const quiet = async () => ({ passed: true, rules: [] });
const eraseWall = () => {
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  tap(20, 10);
};
const saveButton = () => screen.getByRole("button", { name: /Save and re-check|Saving/ });
const ctrlS = (init: object = { ctrlKey: true }, target: Element | Window = window) =>
  fireEvent.keyDown(target, { key: "s", ...init });

test("save: the button waits for an edit, then sends the whole map as edited", async () => {
  const onSave = vi.fn<(layout: Layout) => Promise<void>>(async () => {});
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  expect(saveButton()).toBeDisabled();
  eraseWall();
  expect(saveButton()).toBeEnabled();
  fireEvent.click(saveButton());
  expect(onSave).toHaveBeenCalledOnce();
  expect(onSave.mock.calls[0][0]).toMatchObject({ walls: [], markers: layout.markers });
});

test("save: no button without a way to save", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  expect(screen.queryByRole("button", { name: /Save/ })).not.toBeInTheDocument();
});

test("save: an unchanged map can be saved to restart a failed or stalled run, by button and by Ctrl+S", async () => {
  const onSave = vi.fn<(layout: Layout) => Promise<void>>(async () => {});
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} restart check={quiet} />);
  expect(saveButton()).toBeEnabled();
  fireEvent.click(saveButton());
  expect(onSave).toHaveBeenCalledOnce();
  await vi.waitFor(() => expect(saveButton()).toHaveTextContent("Save and re-check"));
  ctrlS();
  expect(onSave).toHaveBeenCalledTimes(2);
});

test("save: an unchanged map is not sent on a run that is not restarting", () => {
  const onSave = vi.fn<(layout: Layout) => Promise<void>>(async () => {});
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  expect(saveButton()).toBeDisabled();
  ctrlS();
  expect(onSave).not.toHaveBeenCalled();
});

test("save: a blank map says to place A, B and X first, then saves with the given words", async () => {
  const onSave = vi.fn<(layout: Layout) => Promise<void>>(async () => {});
  const save = () => screen.getByRole("button", { name: "Save" });
  const blank = { version: 1, size_m: [80, 60], walls: [], covers: [], markers: {}, theme: null, outside: [] } as Draft;
  render(<MapEditor layout={blank} onCancel={() => {}} onSave={onSave} saveLabel="Save" check={quiet} />);
  expect(screen.getByText("Pick a tool and click on the map to start.")).toBeInTheDocument();
  expect(save()).toHaveTextContent("Save");
  expect(save()).toBeDisabled();
  expect(screen.getByText("Place A, B and X first.")).toBeInTheDocument();
  for (const [name, x, y] of [["Spawn A", 10, 10], ["Spawn B", 60, 40], ["Objective X", 30, 25]] as const) {
    fireEvent.click(screen.getByRole("button", { name }));
    tap(x, y);
  }
  expect(screen.queryByText("Place A, B and X first.")).not.toBeInTheDocument();
  expect(save()).toBeEnabled();
  fireEvent.click(save());
  expect(onSave).toHaveBeenCalledOnce();
  expect(onSave.mock.calls[0][0]).toMatchObject({ size_m: [80, 60], markers: { spawn_a: [10, 10], spawn_b: [60, 40], objective: [30, 25] } });
});

test("save: it is off until A, B and X are placed", () => {
  const { markers, ...rest } = layout;
  const noX = { ...rest, markers: { spawn_a: markers.spawn_a, spawn_b: markers.spawn_b } } as Layout;
  render(<MapEditor layout={noX} onCancel={() => {}} onSave={async () => {}} check={quiet} />);
  eraseWall();
  expect(saveButton()).toBeDisabled();
});

test("save: a spinner and a disabled editor while it is on its way", async () => {
  let done: () => void = () => {};
  const onSave = vi.fn(() => new Promise<void>((resolve) => (done = resolve)));
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  eraseWall();
  fireEvent.click(saveButton());
  expect(saveButton()).toBeDisabled();
  expect(saveButton()).toHaveTextContent("Saving…");
  expect(screen.getByRole("button", { name: "Cancel" })).toBeDisabled();
  ctrlS(); // a second save while one is on its way is not sent
  expect(onSave).toHaveBeenCalledOnce();
  done();
  await vi.waitFor(() => expect(saveButton()).toHaveTextContent("Save and re-check"));
});

test("save: a failure says so, keeps the edits and the editor, and Save tries again", async () => {
  const onSave = vi
    .fn<(layout: Layout) => Promise<void>>()
    .mockRejectedValueOnce(new ApiError(0, "network_error", "the server could not be reached"))
    .mockResolvedValue(undefined);
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  eraseWall();
  fireEvent.click(saveButton());
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The map was not saved");
  expect(alert).toHaveTextContent("The server could not be reached. Your edits are kept");
  expect(kinds("wall")).toHaveLength(0);
  expect(saveButton()).toBeEnabled();
  fireEvent.click(saveButton());
  await vi.waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  expect(onSave).toHaveBeenCalledTimes(2);
});

test("save: a refusal from the server is shown in plain words", async () => {
  const onSave = async () => {
    throw new ApiError(409, "conflict", "the map changed since you opened the editor");
  };
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  eraseWall();
  fireEvent.click(saveButton());
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The map can't be saved now: the map changed since you opened the editor. Your edits are kept",
  );
});

test("save: Ctrl+S and Cmd+S save and stop the browser's own dialog", () => {
  const onSave = vi.fn<(layout: Layout) => Promise<void>>(async () => {});
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  expect(fireEvent.keyDown(window, { key: "s", ctrlKey: true })).toBe(false); // preventDefault was called
  expect(onSave).not.toHaveBeenCalled(); // nothing to save yet
  eraseWall();
  expect(fireEvent.keyDown(window, { key: "s", metaKey: true })).toBe(false);
  expect(onSave).toHaveBeenCalledOnce();
});

test("save: a lock reason turns Save and Ctrl+S off, says why, and lifts when it goes", () => {
  const onSave = vi.fn<(layout: Layout) => Promise<void>>(async () => {});
  const reason = "Approve or skip the round first";
  const props = { layout, onCancel: () => {}, onSave, check: quiet };
  const { rerender } = render(<MapEditor {...props} />);
  eraseWall();
  expect(saveButton()).toBeEnabled();
  rerender(<MapEditor {...props} lockReason={reason} />);
  expect(saveButton()).toBeDisabled();
  expect(saveButton()).toHaveAccessibleDescription(reason);
  fireEvent.click(saveButton());
  ctrlS();
  expect(onSave).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Cancel" })).toBeEnabled();
  rerender(<MapEditor {...props} lockReason={null} />);
  expect(screen.queryByText(reason)).not.toBeInTheDocument();
  expect(saveButton()).toBeEnabled();
  ctrlS();
  expect(onSave).toHaveBeenCalledOnce();
});

test("save: other S presses do not save", () => {
  const onSave = vi.fn<(layout: Layout) => Promise<void>>(async () => {});
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  eraseWall();
  ctrlS({});
  ctrlS({ ctrlKey: true, shiftKey: true });
  ctrlS({ ctrlKey: true, altKey: true });
  expect(onSave).not.toHaveBeenCalled();
});

test("save: Ctrl+S is left alone while a text box has the focus", () => {
  const onSave = vi.fn<(layout: Layout) => Promise<void>>(async () => {});
  render(
    <>
      <input aria-label="Note" />
      <MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />
    </>,
  );
  eraseWall();
  const note = screen.getByLabelText("Note");
  note.focus();
  ctrlS({ ctrlKey: true }, note);
  expect(onSave).not.toHaveBeenCalled();
  ctrlS({ ctrlKey: true }, screen.getByRole("button", { name: "Wall" }));
  expect(onSave).toHaveBeenCalledOnce();
});

test("save: Ctrl+S does not save under the discard question", () => {
  const onSave = vi.fn<(layout: Layout) => Promise<void>>(async () => {});
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  eraseWall();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  ctrlS();
  expect(onSave).not.toHaveBeenCalled();
});

const rule = (id: number, passed: boolean): RuleResult => ({
  id,
  name: `Rule name ${id}`,
  kind: "must",
  passed,
  value: null,
  threshold: null,
  unit: "",
  explanation: `Why ${id}`,
  location: [],
});

test("live rules: the rule list and the bots line show once the check answers", async () => {
  const check = vi.fn<(layout: Layout) => Promise<LayoutCheck>>(async () => ({ passed: false, rules: [rule(2, false), rule(1, true)] }));
  render(<MapEditor layout={layout} onCancel={() => {}} check={check} />);
  const rules = await screen.findByRole("region", { name: "Rule results" });
  expect(rules).toHaveTextContent("1 need work");
  expect(rules).toHaveTextContent("Rule 2: Rule name 2");
  expect(screen.getByText(/Bots: not run yet\. They play after Save and re-check\./)).toBeInTheDocument();
  expect(check).toHaveBeenCalledTimes(1);
  expect(check.mock.calls[0][0]).toMatchObject({ markers: layout.markers });
});

test("live rules: an edit is checked again a moment later", async () => {
  const check = vi.fn<(layout: Layout) => Promise<LayoutCheck>>(async () => ({ passed: true, rules: [rule(1, true)] }));
  render(<MapEditor layout={layout} onCancel={() => {}} check={check} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  tap(60, 40);
  expect(check).toHaveBeenCalledTimes(1);
  await vi.waitFor(() => expect(check).toHaveBeenCalledTimes(2));
  expect(check.mock.calls[1][0].walls).toHaveLength(2);
});

test("live rules: until A, B and X are placed it says so and asks nothing", async () => {
  const check = vi.fn(async () => ({ passed: true, rules: [] }));
  const { markers, ...rest } = layout;
  const noX = { ...rest, markers: { spawn_a: markers.spawn_a, spawn_b: markers.spawn_b } } as Layout;
  render(<MapEditor layout={noX} onCancel={() => {}} check={check} />);
  expect(screen.getByText("Place A, B and X to check the rules")).toBeInTheDocument();
  expect(screen.getByText(/Bots: not run yet\. They play after Save and re-check\./)).toBeInTheDocument();
  await new Promise((done) => setTimeout(done, 400));
  expect(check).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "Objective X" }));
  tap(44, 29);
  expect(screen.queryByText("Place A, B and X to check the rules")).not.toBeInTheDocument();
  await vi.waitFor(() => expect(check).toHaveBeenCalledTimes(1));
});

test.each([
  ["a check that says some rules fail", async () => ({ passed: false, rules: [rule(2, false), rule(3, false), rule(1, true)] }), "2 need work · checked live"],
  ["a check that says every rule holds", async () => ({ passed: true, rules: [rule(1, true)] }), "all hold · checked live"],
  ["a check that has not answered yet", () => new Promise<LayoutCheck>(() => {}), "checking…"],
  ["a check that fails", async () => { throw new Error("down"); }, "not checked"],
])("live rules: the sheet header says what %s", async (_name, answer, meta) => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={answer as () => Promise<LayoutCheck>} />);
  const header = screen.getByRole("region", { name: "Rules" }).querySelector("h2")?.parentElement;
  await vi.waitFor(() => expect(header).toHaveTextContent(new RegExp(`Rules\\s*${meta}$`)));
});

test("live rules: the sheet header says it waits for A, B and X", () => {
  const { markers, ...rest } = layout;
  const noX = { ...rest, markers: { spawn_a: markers.spawn_a, spawn_b: markers.spawn_b } } as Layout;
  render(<MapEditor layout={noX} onCancel={() => {}} check={async () => ({ passed: true, rules: [] })} />);
  expect(screen.getByRole("region", { name: "Rules" }).querySelector("h2")?.parentElement).toHaveTextContent(/^Rules\s*waiting for A, B, X$/);
});

test("the Full / Low choice names what it draws and the keys are chips outside the button names", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={async () => {}} />);
  expect(screen.queryByText("low wall = fence")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  expect(screen.getByText("full wall")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Low" }));
  expect(screen.getByText("low wall = fence")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Low" })).toHaveTextContent("LowL");
  expect(screen.getByRole("button", { name: "Save and re-check" })).toBeInTheDocument();
});

test("live rules: a failed check says so and Try again asks again", async () => {
  const check = vi.fn().mockRejectedValueOnce(new Error("down")).mockResolvedValue({ passed: true, rules: [rule(1, true)] });
  render(<MapEditor layout={layout} onCancel={() => {}} check={check} />);
  expect(await screen.findByText("Rule check failed")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByRole("region", { name: "Rule results" })).toBeInTheDocument();
  expect(screen.queryByText("Rule check failed")).not.toBeInTheDocument();
});

test("live rules: a busy server shows a waiting line, keeps the last rules and asks again", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  try {
    const busy = new ApiError(503, "busy", "the server is busy checking maps; try again shortly");
    const check = vi.fn().mockRejectedValueOnce(busy).mockResolvedValue({ passed: true, rules: [rule(1, true)] });
    render(<MapEditor layout={layout} onCancel={() => {}} check={check} />);
    expect(await screen.findByText(/The server is busy checking other maps/)).toBeInTheDocument();
    expect(screen.queryByText("Rule check failed")).not.toBeInTheDocument();
    await act(async () => void vi.advanceTimersByTime(1100));
    expect(await screen.findByRole("region", { name: "Rule results" })).toBeInTheDocument();
    expect(screen.queryByText(/The server is busy/)).not.toBeInTheDocument();
    expect(check).toHaveBeenCalledTimes(2);
  } finally {
    vi.useRealTimers();
  }
});

test.each([
  [
    new ApiError(422, "validation_error", "the request is not valid", [
      { loc: ["layout", "walls"], message: "Value error, at most 150 walls; this has 151", type: "value_error" },
    ]),
    "The map has 151 walls, and a map can have at most 150. Remove some.",
  ],
  [
    new ApiError(422, "validation_error", "the request is not valid", [
      { loc: ["layout", "size_m", "0"], message: "Input should be less than or equal to 250", type: "less_than_equal" },
    ]),
    "A map can be at most 250 m wide and 250 m deep. Make the map smaller.",
  ],
  [
    new ApiError(413, "too_large", "the layout is larger than 1 MB"),
    "The map is too big to send (over 1 MB). Remove some walls or covers.",
  ],
])("live rules: a map over a size limit says which and what to do, and offers no Try again", async (error, text) => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={vi.fn().mockRejectedValue(error)} />);
  expect(await screen.findByText("The map is too big to check")).toBeInTheDocument();
  expect(screen.getByText(text)).toBeInTheDocument();
  expect(screen.queryByText(/rules are checked again/)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
});

test("save: a map over a size limit is refused in words that name the limit", async () => {
  const onSave = async () => {
    throw new ApiError(422, "validation_error", "the request is not valid", [
      { loc: ["layout", "covers"], message: "Value error, at most 100 covers; this has 101", type: "value_error" },
    ]);
  };
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  eraseWall();
  fireEvent.click(saveButton());
  expect(await screen.findByRole("alert")).toHaveTextContent("The map has 101 covers, and a map can have at most 100.");
});

const photo = () => screen.queryByTestId("editor-photo");

test("photo: the picture covers the whole map, corner to corner in metres", async () => {
  picturesLoad(true);
  const tall: Layout = { ...layout, size_m: [80, 53.333] };
  render(<MapEditor layout={tall} onCancel={() => {}} photoUrl="http://api.test/runs/r1/sketch.png" />);
  const image = await screen.findByTestId("editor-photo");
  expect(image).toHaveAttribute("href", "http://api.test/runs/r1/sketch.png");
  expect(image).toHaveAttribute("x", "0");
  expect(image).toHaveAttribute("y", "0");
  expect(image).toHaveAttribute("width", "80");
  expect(image).toHaveAttribute("height", "53.333");
  expect(image).toHaveAttribute("preserveAspectRatio", "none");
  expect(image).toHaveAttribute("pointer-events", "none");
});

test("photo: the slider sets its opacity and the switch hides it", async () => {
  picturesLoad(true);
  render(<MapEditor layout={layout} onCancel={() => {}} photoUrl="http://api.test/runs/r1/sketch.png" />);
  await screen.findByTestId("editor-photo");
  expect(photo()).toHaveAttribute("opacity", "0.4");
  fireEvent.change(screen.getByRole("slider", { name: "Photo opacity" }), { target: { value: "70" } });
  expect(photo()).toHaveAttribute("opacity", "0.7");
  fireEvent.click(screen.getByRole("button", { name: "Show the photo" }));
  expect(photo()).not.toBeInTheDocument();
  expect(screen.getByRole("slider", { name: "Photo opacity" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "Show the photo" }));
  expect(photo()).toHaveAttribute("opacity", "0.7");
});

test("photo: a click on the map still lands where the cursor is", async () => {
  picturesLoad(true);
  render(<MapEditor layout={layout} onCancel={() => {}} photoUrl="http://api.test/runs/r1/sketch.png" />);
  await screen.findByTestId("editor-photo");
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  tap(60, 40);
  expect(kinds("wall")).toHaveLength(2);
});

test("photo: no controls and no picture when the run has none", async () => {
  picturesLoad(false);
  render(<MapEditor layout={layout} onCancel={() => {}} photoUrl="http://api.test/runs/r1/sketch.png" />);
  await new Promise((done) => setTimeout(done, 10));
  expect(photo()).not.toBeInTheDocument();
  expect(screen.queryByRole("group", { name: "Photo" })).not.toBeInTheDocument();
});

test("photo: nothing is asked for without a url", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  expect(screen.queryByRole("group", { name: "Photo" })).not.toBeInTheDocument();
});

const press = (key: string, init: object = {}, target: Element | Window = window) =>
  fireEvent.keyDown(target, { key, ...init });
const pressed = (name: string) => document.querySelector(`[aria-label="${name}"]`)?.getAttribute("aria-pressed");
const undoButton = () => screen.getByRole("button", { name: "Undo" });
const redoButton = () => screen.getByRole("button", { name: "Redo" });

test.each([
  ["v", "Select"], ["w", "Wall"], ["c", "Cover"],
  ["a", "Spawn A"], ["b", "Spawn B"], ["x", "Objective X"], ["e", "Erase"],
])("keys: %s picks the %s tool", (key, name) => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  press(key === "v" ? "e" : "v"); // start on another tool
  press(key);
  expect(pressed(name)).toBe("true");
});

test("keys: L and F pick Low and Full for Wall or Cover; from another tool they pick Cover", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  const height = () => within(screen.getByRole("group", { name: "Height" })).getAllByRole("button").map((b) => b.getAttribute("aria-pressed"));
  expect(height()).toEqual(["false", "false"]); // Select has no choice
  press("l");
  expect(pressed("Cover")).toBe("true");
  expect(height()).toEqual(["false", "true"]);
  press("w");
  expect(height()).toEqual(["true", "false"]); // Wall keeps its own choice
  press("l");
  expect(pressed("Wall")).toBe("true");
  expect(height()).toEqual(["false", "true"]);
  press("f");
  expect(height()).toEqual(["true", "false"]);
});

test("Wall with Low draws a fence: a low cover with the fence flag, not a wall", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  fireEvent.click(screen.getByRole("button", { name: "Low" }));
  expect(pressed("Wall")).toBe("true");
  expect(pressed("Low")).toBe("true");
  tap(50, 40);
  tap(60, 40);
  expect(kinds("wall")).toHaveLength(1); // only the one that was there
  expect(kinds("cover-low")).toHaveLength(2);
  fireEvent.click(screen.getByRole("button", { name: "Full" }));
  tap(50, 45);
  tap(60, 45);
  expect(kinds("wall")).toHaveLength(2);
});

test("Cover with Low or Full draws that height", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  fireEvent.click(screen.getByRole("button", { name: "Cover" }));
  for (const [name, kind] of [["Full", "cover-full"], ["Low", "cover-low"]] as const) {
    fireEvent.click(screen.getByRole("button", { name }));
    const before = kinds(kind).length;
    for (const [x, y] of [[50, 40], [56, 40], [56, 46], [50, 40]]) tap(x, y);
    expect(kinds(kind)).toHaveLength(before + 1);
  }
});

test("keys: Delete removes the selected item, Ctrl+Z brings it back, Ctrl+Shift+Z removes it again", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  pointer("pointerDown", 10, 10); // a wall end, with the Select tool
  pointer("pointerUp", 10, 10);
  press("Delete");
  expect(kinds("wall")).toHaveLength(0);
  press("z", { ctrlKey: true });
  expect(kinds("wall")).toHaveLength(1);
  press("Z", { metaKey: true, shiftKey: true });
  expect(kinds("wall")).toHaveLength(0);
});

test("keys: Esc ends the wall chain in progress", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  press("w");
  tap(50, 40);
  press("Escape");
  tap(60, 40); // starts a new chain: no wall yet
  expect(kinds("wall")).toHaveLength(1);
});

test("keys: Undo and Redo buttons wait for something to undo or redo, and do it", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  expect(undoButton()).toBeDisabled();
  expect(redoButton()).toBeDisabled();
  eraseWall();
  expect(undoButton()).toBeEnabled();
  fireEvent.click(undoButton());
  expect(kinds("wall")).toHaveLength(1);
  expect(undoButton()).toBeDisabled();
  expect(redoButton()).toBeEnabled();
  fireEvent.click(redoButton());
  expect(kinds("wall")).toHaveLength(0);
});

test("keys: letters are left alone while typing, with Ctrl or Alt, and with Shift", () => {
  render(
    <>
      <input aria-label="Note" />
      <MapEditor layout={layout} onCancel={() => {}} check={quiet} />
    </>,
  );
  const note = screen.getByLabelText("Note");
  press("w", {}, note);
  expect(pressed("Wall")).toBe("false");
  press("w", { altKey: true });
  press("W", { shiftKey: true });
  press("w", { ctrlKey: true });
  expect(pressed("Wall")).toBe("false");
  eraseWall();
  press("z", { ctrlKey: true }, note);
  expect(kinds("wall")).toHaveLength(0); // the text box keeps its own undo
});

test("keys: a tooltip names the tool and its key", async () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  fireEvent.focus(screen.getByRole("button", { name: "Cover" }));
  await vi.waitFor(() =>
    expect(document.querySelector('[data-slot="tooltip-content"]')).toHaveTextContent("Cover (C)"),
  );
});

test("keys: ? opens the shortcuts list, the keys wait while it is open, Close shuts it", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} onSave={async () => {}} />);
  press("?", { shiftKey: true });
  const dialog = screen.getByRole("dialog", { name: "Keyboard shortcuts" });
  expect(dialog).toHaveTextContent("Save and re-check");
  expect(dialog).toHaveTextContent("Delete the selected item");
  expect(dialog).toHaveTextContent("Show this list");
  press("w");
  expect(pressed("Wall")).toBe("false");
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  press("w");
  expect(pressed("Wall")).toBe("true");
});

test("keys: the Keyboard shortcuts button opens the same list", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  fireEvent.click(screen.getByRole("button", { name: /Keyboard shortcuts/ }));
  expect(screen.getByRole("dialog", { name: "Keyboard shortcuts" })).toBeInTheDocument();
});

test("keys: nothing but the save key is read while a save is on its way", () => {
  const onSave = vi.fn(() => new Promise<void>(() => {}));
  render(<MapEditor layout={layout} onCancel={() => {}} onSave={onSave} check={quiet} />);
  eraseWall();
  fireEvent.click(saveButton());
  press("w");
  press("z", { ctrlKey: true });
  expect(pressed("Wall")).toBe("false");
  expect(kinds("wall")).toHaveLength(0);
});

const spawnAx = () => screen.getByRole("img", { name: "Spawn A" }).querySelector("circle")?.getAttribute("cx");

test("keys: a tool key does nothing in the middle of a drag", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  pointer("pointerDown", 18, 26);
  pointer("pointerMove", 25, 26);
  press("w");
  expect(pressed("Wall")).toBe("false");
  expect(pressed("Select")).toBe("true");
  pointer("pointerUp", 25, 26);
  expect(spawnAx()).toBe("25");
});

test("keys: Esc cancels a drag, and with nothing in progress it deselects", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  pointer("pointerDown", 18, 26);
  pointer("pointerMove", 25, 26);
  expect(spawnAx()).toBe("25");
  press("Escape");
  expect(spawnAx()).toBe("18");
  pointer("pointerUp", 25, 26);
  expect(spawnAx()).toBe("18");
  expect(undoButton()).toBeDisabled(); // a cancelled drag is no step

  pointer("pointerDown", 10, 10); // select a wall end
  pointer("pointerUp", 10, 10);
  press("Escape");
  press("Delete"); // nothing is selected any more
  expect(kinds("wall")).toHaveLength(1);
});

test("keys: Undo and Redo buttons are off in the middle of a drag", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  eraseWall();
  fireEvent.click(undoButton());
  fireEvent.click(screen.getByRole("button", { name: "Select" }));
  expect(redoButton()).toBeEnabled();
  pointer("pointerDown", 18, 26);
  pointer("pointerMove", 25, 26);
  expect(undoButton()).toBeDisabled();
  expect(redoButton()).toBeDisabled();
  pointer("pointerUp", 25, 26);
  expect(undoButton()).toBeEnabled();
});

test("keys: while the discard question is open no other key is read", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  eraseWall();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  press("w");
  press("z", { ctrlKey: true });
  press("?", { shiftKey: true });
  expect(pressed("Wall")).toBe("false");
  expect(kinds("wall")).toHaveLength(0);
  expect(screen.queryByRole("dialog", { name: "Keyboard shortcuts" })).not.toBeInTheDocument();
});

test("keys: with the photo slider focused, letters and Delete still reach the editor", async () => {
  picturesLoad(true);
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} photoUrl="http://api.test/runs/r1/sketch.png" />);
  const slider = await screen.findByRole("slider", { name: "Photo opacity" });
  slider.focus();
  press("w", {}, slider);
  expect(pressed("Wall")).toBe("true");
  press("v", {}, slider);
  pointer("pointerDown", 10, 10);
  pointer("pointerUp", 10, 10);
  press("Delete", {}, slider);
  expect(kinds("wall")).toHaveLength(0);
});

test("keys: the listener goes away with the editor", () => {
  const { unmount } = render(<MapEditor layout={layout} onCancel={() => {}} onSave={async () => {}} check={quiet} />);
  expect(fireEvent.keyDown(window, { key: "s", ctrlKey: true })).toBe(false); // read: default prevented
  unmount();
  expect(fireEvent.keyDown(window, { key: "s", ctrlKey: true })).toBe(true); // nobody is listening
});

test("keys: keys that belong to another part of the page are left alone", () => {
  render(
    <>
      <button>Walk</button>
      <MapEditor layout={layout} onCancel={() => {}} check={quiet} />
    </>,
  );
  const walk = screen.getByRole("button", { name: "Walk" });
  press("w", {}, walk); // focus in the 3D panel
  press("e", {}, walk);
  press("Delete", {}, walk);
  expect(pressed("Wall")).toBe("false");
  expect(pressed("Erase")).toBe("false");
  press("w", {}, document.body); // the page itself counts as the editor's
  expect(pressed("Wall")).toBe("true");
});

test("keys: while the pointer is locked in the 3D view (walking with WASD) the editor reads nothing", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} check={quiet} />);
  pointer("pointerDown", 10, 10); // a selected wall end
  pointer("pointerUp", 10, 10);
  Object.defineProperty(document, "pointerLockElement", { configurable: true, get: () => document.body });
  try {
    for (const k of ["w", "a", "e", "f"]) press(k);
    press("Delete");
    press("Escape");
    expect(pressed("Select")).toBe("true");
    expect(kinds("wall")).toHaveLength(1);
  } finally {
    Reflect.deleteProperty(document, "pointerLockElement");
  }
  press("e"); // the lock is over
  expect(pressed("Erase")).toBe("true");
});

test("keys: while another dialog of the page is open (a question) the editor reads nothing", () => {
  render(
    <>
      <div role="dialog" aria-label="Which fix do you approve?" />
      <MapEditor layout={layout} onCancel={() => {}} check={quiet} />
    </>,
  );
  press("w");
  press("Escape");
  press("Delete");
  expect(pressed("Wall")).toBe("false");
});

const LEFT_OUT: LeftOutInk[] = [
  { kind: "specks", box: [5, 40, 0.5, 0.5] },
  { kind: "specks", box: [8, 41, 0.5, 0.5] },
  { kind: "note", box: [10, 52, 30, 3] },
];

test("left-out ink is drawn greyed, one label for the pen dots and one for the note", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} leftOut={LEFT_OUT} />);
  const boxes = document.querySelectorAll('[data-testid="left-out"] rect');
  expect(boxes).toHaveLength(3);
  for (const box of boxes) expect(box).toHaveClass("stroke-muted-foreground");
  expect(kinds("specks")).toHaveLength(2);
  expect(kinds("note")).toHaveLength(1);
  const labels = [...document.querySelectorAll('[data-testid="left-out"] text')].map((t) => t.textContent);
  expect(labels).toEqual(["left out: pen dots", "left out: note"]);
  const note = kinds("note")[0].querySelector("rect")!;
  expect(Number(note.getAttribute("x"))).toBeCloseTo(10 - 0.3);
  expect(Number(note.getAttribute("width"))).toBeCloseTo(30.6);
});

test("left-out ink is only shown: it cannot be picked or erased, and the map stays unedited", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} leftOut={LEFT_OUT} />);
  tap(25, 53); // on the note
  expect(document.querySelectorAll('[data-testid="left-out"] rect')).toHaveLength(3);
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  tap(25, 53);
  expect(kinds("wall")).toHaveLength(1);
  expect(document.querySelectorAll('[data-testid="left-out"] rect')).toHaveLength(3);
  expect(screen.getByRole("button", { name: "Undo" })).toBeDisabled();
});

test("a kind the editor does not know is shown as plain left-out ink", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} leftOut={[{ kind: "smudge", box: [5, 5, 2, 2] }]} />);
  expect(screen.getByText("left out")).toBeInTheDocument();
});

test("no left-out ink, no layer", () => {
  render(<MapEditor layout={layout} onCancel={() => {}} />);
  expect(screen.queryByTestId("left-out")).not.toBeInTheDocument();
});
