import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { DrawPage } from "./draw-page";

// jsdom has no WebGL: the scene is a stand-in that counts the walls of the model it was given.
vi.mock("@/components/three-scene", () => ({
  default: ({ model }: { model: { children: { name: string }[] } }) => (
    <div data-testid="preview-scene">{model.children.filter((c) => c.name === "wall").length} walls</div>
  ),
}));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }), usePathname: () => "/" }));

const fetchMock = vi.fn();
const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

// The canvas shows -2..82 by -2..62 m across 840 x 640 px: 10 px per metre.
const RECT = { left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}) };
const tap = (x: number, y: number) => {
  const at = { clientX: (x + 2) * 10, clientY: (y + 2) * 10, button: 0, pointerId: 1 };
  const canvas = screen.getByTestId("map-editor-canvas");
  fireEvent.pointerDown(canvas, at);
  fireEvent.pointerUp(canvas, at);
};
const place = (name: string, x: number, y: number) => {
  fireEvent.click(screen.getByRole("button", { name }));
  tap(x, y);
};

beforeEach(() => {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue(RECT);
  vi.stubGlobal("fetch", fetchMock);
  fetchMock.mockImplementation(async (url: string) =>
    String(url).endsWith("/check") ? json({ passed: true, rules: [] }) : json({ id: "run 1" }, 202),
  );
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  fetchMock.mockReset();
  push.mockReset();
});

test("opens an 80 by 60 m map with its outline drawn and Save off", () => {
  render(<DrawPage />);
  expect(screen.getByText(/Pick a tool and click on the map to start\. The outline is already drawn/)).toBeInTheDocument();
  expect(screen.getByText(/Map 80 × 60 m/)).toBeInTheDocument();
  expect(screen.getByLabelText(/Map editor, 80 by 60 metres, 4 walls/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Save" })).toBeDisabled();
});

test("the outline is four walls along the edge and is saved with the drawing", async () => {
  render(<DrawPage />);
  place("Spawn A", 10, 10);
  place("Spawn B", 60, 40);
  place("Objective X", 30, 25);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(push).toHaveBeenCalled());
  const run = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/runs"))!;
  expect(JSON.parse(run[1].body).layout.walls).toEqual([
    { a: [0, 0], b: [80, 0] },
    { a: [80, 0], b: [80, 60] },
    { a: [80, 60], b: [0, 60] },
    { a: [0, 60], b: [0, 0] },
  ]);
});

test("Back to start in the header leaves an untouched map and asks about an edited one", () => {
  render(<DrawPage />);
  place("Spawn A", 10, 10);
  fireEvent.click(screen.getByRole("button", { name: "Back to start" }));
  expect(push).not.toHaveBeenCalled();
  expect(screen.getByText("Discard your changes?")).toBeInTheDocument();
});

test("Back to start on an untouched map goes to the start page", () => {
  render(<DrawPage />);
  fireEvent.click(screen.getByRole("button", { name: "Back to start" }));
  expect(push).toHaveBeenCalledWith("/");
});

test("Save posts the layout as a new run and opens it", async () => {
  render(<DrawPage />);
  place("Spawn A", 10, 10);
  place("Spawn B", 60, 40);
  place("Objective X", 30, 25);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/run%201"));
  const run = fetchMock.mock.calls.find(([url]) => String(url).endsWith("/runs"))!;
  expect(run[1].method).toBe("POST");
  expect(JSON.parse(run[1].body).layout.markers).toEqual({ spawn_a: [10, 10], spawn_b: [60, 40], objective: [30, 25] });
});

test("a refused map stays on the page with the drawing kept", async () => {
  fetchMock.mockImplementation(async (url: string) =>
    String(url).endsWith("/check")
      ? json({ passed: true, rules: [] })
      : json({ error: { code: "validation_error", message: "bad" } }, 422),
  );
  render(<DrawPage />);
  place("Spawn A", 10, 10);
  place("Spawn B", 60, 40);
  place("Objective X", 30, 25);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(await screen.findByText("The map was not saved")).toBeInTheDocument();
  expect(push).not.toHaveBeenCalled();
  expect(screen.getByRole("button", { name: "Save" })).toBeEnabled();
});

test("Cancel on an untouched map goes back to the start page", () => {
  render(<DrawPage />);
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(push).toHaveBeenCalledWith("/");
});

test("Back to start is off while the drawing is being saved", async () => {
  let finish: (response: Response) => void = () => {};
  fetchMock.mockImplementation(
    (url: string) =>
      String(url).endsWith("/check")
        ? Promise.resolve(json({ passed: true, rules: [] }))
        : new Promise<Response>((resolve) => (finish = resolve)),
  );
  render(<DrawPage />);
  place("Spawn A", 10, 10);
  place("Spawn B", 60, 40);
  place("Objective X", 30, 25);
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Back to start" })).toBeDisabled());
  fireEvent.click(screen.getByRole("button", { name: "Back to start" }));
  expect(push).not.toHaveBeenCalled();
  finish(json({ id: "run 1" }, 202));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/run%201"));
  expect(push).toHaveBeenCalledTimes(1);
});

test("the 3D preview starts with the outline and follows what is drawn", async () => {
  render(<DrawPage />);
  expect(await screen.findByTestId("preview-scene")).toHaveTextContent("4 walls");
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  tap(20, 20);
  tap(40, 20);
  await waitFor(() => expect(screen.getByTestId("preview-scene")).toHaveTextContent("5 walls"));
});
