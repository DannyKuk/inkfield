import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { RunEvent } from "@/lib/api";
import { RunMap as MapPanel, api, done, fetchMock, layoutV2, played, runBody, setupMapApi } from "./map-panel.fixtures";

// jsdom has no WebGL: the scene is a stand-in that counts the walls of the model it was given.
vi.mock("@/components/three-scene", () => ({
  default: ({ model }: { model: { children: { name: string }[] } }) => (
    <div data-testid="preview-scene">{model.children.filter((c) => c.name === "wall").length} walls</div>
  ),
}));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));

setupMapApi();

test("Edit map swaps the editor in for the map and rules; Cancel with no edits brings them back", async () => {
  render(<MapPanel runId="r1" events={played} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  expect(screen.getByRole("region", { name: "Map editor" })).toBeInTheDocument();
  expect(screen.queryByTestId("map-2d")).not.toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Rule results" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(await screen.findByTestId("map-2d")).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Rule results" })).toBeInTheDocument();
});

test("an edit made on the canvas: Cancel asks, Keep editing keeps it, Discard returns to the original map", async () => {
  // The canvas shows -2..82 by -2..62 m across 840 x 640 px: 10 px per metre.
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
  });
  const walls = () => document.querySelectorAll('[data-kind="wall"]');
  const tap = (x: number, y: number) => {
    const at = { clientX: (x + 2) * 10, clientY: (y + 2) * 10, button: 0, pointerId: 1 };
    fireEvent.pointerDown(screen.getByTestId("map-editor-canvas"), at);
    fireEvent.pointerUp(screen.getByTestId("map-editor-canvas"), at);
  };

  render(<MapPanel runId="r1" events={played} />);
  await screen.findByRole("region", { name: "Rule results" });
  expect(walls()).toHaveLength(1);
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  tap(60, 40);
  expect(walls()).toHaveLength(2);

  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.getByText("Discard your changes?")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
  expect(screen.getByRole("region", { name: "Map editor" })).toBeInTheDocument();
  expect(walls()).toHaveLength(2);

  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(await screen.findByTestId("map-2d")).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Map editor" })).not.toBeInTheDocument();
  expect(walls()).toHaveLength(1); // the original layout
  expect(screen.getByRole("region", { name: "Rule results" })).toBeInTheDocument();
  vi.restoreAllMocks();
});

test("the editor traces the run's sheet picture, from <api>/runs/<id>/sketch.png", async () => {
  // jsdom loads no pictures: a stand-in `Image` that loads at once.
  class FakeImage {
    onload: (() => void) | null = null;
    set src(_: string) {
      queueMicrotask(() => this.onload?.());
    }
  }
  vi.stubGlobal("Image", FakeImage);
  render(<MapPanel runId="r1" events={played} baseUrl="http://api.test/" />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  const photo = await screen.findByTestId("editor-photo");
  expect(photo).toHaveAttribute("href", "http://api.test/runs/r1/sketch.png");
});

test("the editor shows the ink the reader left out, from <api>/runs/<id>/left-out", async () => {
  const left_out = [
    { kind: "specks", box: [5, 40, 0.5, 0.5] },
    { kind: "note", box: [10, 52, 30, 3] },
  ];
  const plain = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (url: string) =>
    url.endsWith("/left-out") ? new Response(JSON.stringify({ left_out })) : plain(url),
  );
  render(<MapPanel runId="r1" events={played} baseUrl="http://api.test/" />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  await screen.findByText("left out: note");
  expect(screen.getByText("left out: pen dots")).toBeInTheDocument();
  expect(fetchMock.mock.calls.map(([url]) => url)).toContain("http://api.test/runs/r1/left-out");
  fetchMock.mockImplementation(plain);
});

test("Save and re-check sends the edit on the version it opened, closes the editor and shows the new version", async () => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
  });
  const tap = (x: number, y: number) => {
    const at = { clientX: (x + 2) * 10, clientY: (y + 2) * 10, button: 0, pointerId: 1 };
    fireEvent.pointerDown(screen.getByTestId("map-editor-canvas"), at);
    fireEvent.pointerUp(screen.getByTestId("map-editor-canvas"), at);
  };
  const onSaved = vi.fn();
  const view = render(<MapPanel runId="r1" events={done} baseUrl="http://api.test" onSaved={onSaved} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  tap(60, 40);
  fireEvent.click(screen.getByRole("button", { name: "Save and re-check" }));

  await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
  expect(screen.queryByRole("region", { name: "Map editor" })).not.toBeInTheDocument();
  const post = fetchMock.mock.calls.find(([url]) => url.endsWith("/runs/r1/layout")) as unknown as [string, RequestInit];
  expect(post[1].method).toBe("POST");
  const body = JSON.parse(String(post[1].body));
  expect(body.base_version).toBe(1);
  expect(body.layout.walls).toHaveLength(2);

  // The server stores the edit and its `edited` event; the panel fetches the layout again.
  api.run = {
    ...runBody(layoutV2, [1, 2]),
    versions: [
      { version: 1, stage: "read", note: "as read" },
      { version: 2, stage: "edit", note: "Edited" },
    ],
  };
  view.rerender(<MapPanel runId="r1" events={[...played, { event: "edited", data: { version: 2 } }]} baseUrl="http://api.test" />);
  expect(await screen.findByText("Map v2")).toBeInTheDocument();
  expect(screen.getByText("Edited")).toBeInTheDocument();
  vi.restoreAllMocks();
});

test("a failed save keeps the editor open with the edit", async () => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
  });
  const failing = vi.fn(async (url: string) =>
    url.endsWith("/layout")
      ? new Response(JSON.stringify({ error: { code: "conflict", message: "the run is running" } }), { status: 409 })
      : fetchMock(url),
  );
  vi.stubGlobal("fetch", failing);
  const onSaved = vi.fn();
  render(<MapPanel runId="r1" events={done} onSaved={onSaved} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  fireEvent.click(screen.getByRole("button", { name: "Erase" }));
  const at = { clientX: 70, clientY: 20, button: 0, pointerId: 1 }; // the wall's middle, (5, 0) m
  fireEvent.pointerDown(screen.getByTestId("map-editor-canvas"), at);
  fireEvent.pointerUp(screen.getByTestId("map-editor-canvas"), at);
  fireEvent.click(screen.getByRole("button", { name: "Save and re-check" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("the run is running");
  expect(screen.getByRole("region", { name: "Map editor" })).toBeInTheDocument();
  expect(onSaved).not.toHaveBeenCalled();
  vi.restoreAllMocks();
});

test.each([
  ["a finished run", { event: "finished", data: { status: "done", cost_usd: 0 } }, false],
  ["a stalled run", { event: "finished", data: { status: "stalled", cost_usd: 0 } }, true],
  ["a failed run", { event: "error", data: { stage: "scene", message: "Boom." } }, true],
] as [string, RunEvent, boolean][])("an unchanged map can be saved on %s only to restart it", async (_name, end, enabled) => {
  render(<MapPanel runId="r1" events={[...played, end]} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  const save = screen.getByRole("button", { name: "Save and re-check" });
  if (enabled) expect(save).toBeEnabled();
  else expect(save).toBeDisabled();
});

test("the editor has a tool bar, the canvas, the rules and the live 3D preview", async () => {
  render(<MapPanel runId="r1" events={done} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  expect(screen.getByRole("toolbar", { name: "Editor tools" })).toBeInTheDocument();
  expect(screen.getByRole("region", { name: "Rules" })).toHaveTextContent("Bots: not run yet. They play after Save and re-check.");
  expect(screen.getByRole("region", { name: "3D preview" })).toBeInTheDocument();
  expect(await screen.findByTestId("preview-scene")).toHaveTextContent("1 walls");
  expect(screen.getByTestId("editor-status")).toHaveTextContent("editing map v1");
});


test("the 3D preview follows an edit on the canvas, and Cancel leaves no preview behind", async () => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
  });
  const tap = (x: number, y: number) => {
    const at = { clientX: (x + 2) * 10, clientY: (y + 2) * 10, button: 0, pointerId: 1 };
    fireEvent.pointerDown(screen.getByTestId("map-editor-canvas"), at);
    fireEvent.pointerUp(screen.getByTestId("map-editor-canvas"), at);
  };
  render(<MapPanel runId="r1" events={done} />);
  await screen.findByRole("region", { name: "Rule results" });
  fireEvent.click(screen.getByRole("button", { name: "Edit map" }));
  expect(await screen.findByTestId("preview-scene")).toHaveTextContent("1 walls");
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(50, 40);
  tap(60, 40);
  await waitFor(() => expect(screen.getByTestId("preview-scene")).toHaveTextContent("2 walls"));
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  expect(await screen.findByTestId("map-2d")).toBeInTheDocument();
  expect(screen.queryByTestId("preview-scene")).not.toBeInTheDocument();
  vi.restoreAllMocks();
});
