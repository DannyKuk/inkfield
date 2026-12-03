import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import fixture from "@/lib/fix-round.fixture.json";
import { RunView } from "./run-view";

// The real events hook and timeline, with only the browser's EventSource and fetch replaced.
vi.mock("@/components/three-panel", () => ({
  ThreePanel: ({ preview }: { preview?: { label: string } | null }) => <div data-preview={preview?.label ?? ""}>3D test scene</div>,
}));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));
vi.mock("@/components/three-scene", () => ({ default: () => <div>Editor preview scene</div> })); // no WebGL in jsdom

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  readyState = 1;
  lastEventId = "";
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  private listeners = new Map<string, ((m: MessageEvent<string>) => void)[]>();
  constructor(readonly url: string) {
    FakeEventSource.instances.push(this);
  }
  addEventListener(name: string, listener: (m: MessageEvent<string>) => void) {
    this.listeners.set(name, [...(this.listeners.get(name) ?? []), listener]);
  }
  close() {
    this.readyState = 2;
  }
  emit(name: string, data: unknown, id: number) {
    this.lastEventId = String(id);
    const message = new MessageEvent(name, { data: JSON.stringify(data), lastEventId: this.lastEventId });
    act(() => this.listeners.get(name)?.forEach((listener) => listener(message)));
  }
}

const source = () => FakeEventSource.instances.at(-1)!;
const card = (name: string) => screen.getByText(name).closest("[data-status]") as HTMLElement;
const letters = (id: string) => ({
  interrupt_id: id,
  kind: "letters",
  round: 0,
  question: "Which marks are A, B and X?",
  skip: "skip",
  options: ["A", "B", "X"].map((read, i) => ({
    id: `c${i}`,
    label: `Mark ${i + 1}`,
    image: "data:image/png;base64,AA",
    read,
    lost: false,
  })),
});
const area = (id: string) => ({
  interrupt_id: id,
  kind: "block_or_room",
  round: 0,
  question: "Is this a room or a solid block?",
  skip: "skip",
  options: ["room", "block"].map((choice) => ({
    id: choice,
    label: choice === "room" ? "Room with a missing door" : "Solid block",
    area: { polygon: [[0, 0], [4, 0], [4, 3]], area_m2: 6 },
    suggestion: "room",
    probability: 0.7,
  })),
});

const fetchMock = vi.fn();
// Stop fixing from the strip asks first.
const stopFixing = () => {
  fireEvent.click(screen.getByRole("button", { name: "Stop fixing" }));
  fireEvent.click(screen.getByRole("button", { name: "Keep map and stop" }));
};
beforeEach(() => {
  FakeEventSource.instances = [];
  sessionStorage.clear();
  vi.stubGlobal("EventSource", FakeEventSource);
  fetchMock.mockReset().mockResolvedValue(new Response("{}", { status: 202 }));
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

test("events fill the timeline; a read question asks, and the next one reopens the dialog", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "read" }, 1);
  expect(card("Read")).toHaveAttribute("data-status", "running");

  es.emit("question", letters("q1"), 2);
  expect(card("Read")).toHaveAttribute("data-status", "waiting");
  expect(await screen.findByRole("heading", { name: "Which mark is which?" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
  await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(1));
  expect(JSON.parse(fetchMock.mock.calls[0][1].body)).toEqual({
    interrupt_id: "q1",
    answer: JSON.stringify({ c0: "A", c1: "B", c2: "X" }),
  });
  expect(screen.getByRole("button", { name: "Send answer" })).toBeDisabled();

  // The run goes on and asks a second question: fresh dialog, nothing left sending.
  es.emit("stage_started", { stage: "read" }, 3);
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  es.emit("question", area("q2"), 4);
  expect(await screen.findByRole("heading", { name: "Is this a room or a solid block?" })).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: /^Solid block/ })).toBeEnabled();
  expect(screen.getAllByRole("img", { name: /: the area$/ })).toHaveLength(2);
});

test("a second question while the first was hidden or failed starts clean", async () => {
  fetchMock.mockRejectedValue(new TypeError("offline"));
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "read" }, 1);
  es.emit("question", area("q1"), 2);
  fireEvent.click(await screen.findByRole("radio", { name: /^Solid block/ }));
  fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
  expect(await screen.findByText("Couldn't send your answer. Try again.")).toBeInTheDocument();
  es.emit("question", area("q2"), 3);
  await waitFor(() => expect(screen.queryByText("Couldn't send your answer. Try again.")).not.toBeInTheDocument());
  expect(screen.getByRole("radio", { name: /^Solid block/ })).toBeEnabled();
});

test("a replayed stream (after a reload) rebuilds the timeline and reopens the pending question", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  const history: [string, unknown][] = [
    ["stage_started", { stage: "read" }],
    ["stage_finished", { stage: "read" }],
    ["stage_started", { stage: "check" }],
    ["stage_finished", { stage: "check" }],
    ["stage_started", { stage: "playtest" }],
    ["stage_finished", { stage: "playtest" }],
    ["stage_started", { stage: "propose_fixes" }],
    ["stage_finished", { stage: "propose_fixes" }],
    ["stage_started", { stage: "approve" }],
    ["question", { interrupt_id: "q", round: 1, question: "Which fix do you approve?", skip: "skip", options: [{ id: "m", label: "Move X" }] }],
  ];
  history.forEach(([name, data], i) => es.emit(name, data, i + 1));
  expect(card("Playtest")).toHaveAttribute("data-status", "done");
  expect(card("Fix rounds")).toHaveAttribute("data-status", "waiting");
  expect(await screen.findByRole("heading", { name: "Which fix do you approve?" })).toBeInTheDocument();
});

test("round 2: check starts again, so playtest and what follows go back to not started", () => {
  render(<RunView runId="r1" />);
  const es = source();
  const names = ["read", "check", "playtest"];
  let id = 1;
  for (const stage of names) {
    es.emit("stage_started", { stage }, id++);
    es.emit("stage_finished", { stage }, id++);
  }
  expect(card("Playtest")).toHaveAttribute("data-status", "done");
  es.emit("stage_started", { stage: "check" }, id++);
  expect(card("Check")).toHaveAttribute("data-status", "running");
  expect(card("Playtest")).toHaveAttribute("data-status", "not_started");
  expect(card("Read")).toHaveAttribute("data-status", "done");
});

test("a question that belongs to no known stage can still be reopened after Esc", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("question", area("q1"), 1);
  fireEvent.keyDown(await screen.findByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  fireEvent.click(screen.getByRole("button", { name: "Answer question" }));
  expect(await screen.findByRole("dialog")).toBeInTheDocument();
});

test("a malformed question does not take the page down", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "read" }, 1);
  es.emit("question", { interrupt_id: "q1" }, 2);
  expect(await screen.findByRole("dialog")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Inkfield", hidden: true })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Skip" })).not.toBeInTheDocument();
});

const fixProgress = (extra: Record<string, unknown>) => ({
  stage: "propose_fixes",
  progress: 0,
  round: 1,
  rounds: 4,
  round_kind: "spawns",
  phase: "ideas",
  option: null,
  options: null,
  bot_rounds_done: null,
  bot_rounds_total: null,
  ...extra,
});
const fixQuestion = (id: string) => ({ ...fixture.round1, interrupt_id: id });
// The cards also fetch the rule names, so the answers are told apart by their address.
const answers = () => fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/answer"));

test("the strip follows the round and hands over to the question in one step", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "propose_fixes" }, 1);
  es.emit(
    "progress",
    fixProgress({ progress: 0.2, phase: "testing", option: 2, options: 3, bot_rounds_done: 400, bot_rounds_total: 600 }),
    2,
  );
  expect(screen.getByRole("heading", { name: "Fix round 1 of 4: Spawns" })).toBeInTheDocument();
  expect(screen.getByText("option 2 of 3, 400 of 600 bot rounds")).toBeInTheDocument();
  expect(document.querySelector("main")).toHaveAttribute("data-layout", "model"); // the model keeps its place under the floating card

  es.emit("stage_finished", { stage: "propose_fixes" }, 3);
  es.emit("stage_started", { stage: "approve" }, 4);
  expect(screen.getByRole("heading", { name: "Fix round 1 of 4: Spawns" })).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();

  es.emit("question", fixQuestion("q1"), 5);
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2); // in a dialog over the map
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  // The waiting card is gone: the title is the cards' alone.
  expect(screen.getAllByText("Fix round 1 of 4: Spawns")).toHaveLength(1);
});

const press = (key: string) => fireEvent.keyDown(document.body, { key });

test("Hide to see the map leaves a pill on the map, and Show options brings the same cards back", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "approve" }, 1);
  es.emit("question", fixQuestion("q1"), 2);
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(screen.getByRole("button", { name: "Hide to see the map" })).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Hide to see the map" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.queryAllByTestId("fix-card")).toHaveLength(0);
  const pill = screen.getByRole("region", { name: "Fix round waiting for you" });
  expect(pill).toHaveTextContent("Fix round 1 of 4: Spawns · 2 options");
  // The strip keeps its height: no extra line under it for a round.
  expect(screen.queryByRole("button", { name: "Answer question" })).not.toBeInTheDocument();

  fireEvent.click(within(pill).getByRole("button", { name: "Show options" }));
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(screen.queryByRole("region", { name: "Fix round waiting for you" })).not.toBeInTheDocument();
});

const shownOnMap = () => screen.getByText("3D test scene").getAttribute("data-preview");
const showRound = async (question: unknown = fixQuestion("q1")) => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "approve" }, 1);
  es.emit("question", question, 2);
  await screen.findByRole("dialog");
  return es;
};

test("a card's After reaches the map only while the dialog is open: hover shows it, hiding ends it", async () => {
  await showRound();
  expect(shownOnMap()).toBe("");
  const [first] = await screen.findAllByTestId("fix-card");
  fireEvent.mouseEnter(first);
  await waitFor(() => expect(shownOnMap()).toBe("Move spawn B 4 m up"));
  fireEvent.click(screen.getByRole("button", { name: "Hide to see the map" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(shownOnMap()).toBe("");
});

test("Show on map hides the dialog and keeps that card's After on the map; Back to options clears it", async () => {
  await showRound();
  const buttons = await screen.findAllByRole("button", { name: "Show on map" });
  fireEvent.click(buttons[1]);
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  const pill = screen.getByRole("region", { name: "Fix round waiting for you" });
  expect(pill).toHaveTextContent("Showing option 2 on the map");
  expect(shownOnMap()).toBe(fixture.round1.options[1].label);

  fireEvent.click(within(pill).getByRole("button", { name: "Back to options" }));
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(shownOnMap()).toBe("");
  // Hidden again by Hide: the plain pill, nothing kept.
  fireEvent.click(screen.getByRole("button", { name: "Hide to see the map" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("button", { name: "Show options" })).toBeInTheDocument();
  expect(shownOnMap()).toBe("");
});

test("hiding the dialog (button or Esc) puts focus on the pill's button", async () => {
  await showRound();
  fireEvent.click(screen.getByRole("button", { name: "Hide to see the map" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Show options" })).toHaveFocus());

  fireEvent.click(screen.getByRole("button", { name: "Show options" }));
  fireEvent.keyDown(await screen.findByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.getByRole("button", { name: "Show options" })).toHaveFocus());
});

test("the round's dialog is named by its title", async () => {
  await showRound();
  expect(screen.getByRole("dialog")).toHaveAccessibleName("Fix round 1 of 4: Spawns");
  expect(screen.getByRole("dialog")).toHaveAccessibleDescription(/Approve an option/);
});

test("the pill names the Openings step, and a round with no options says Show the round", async () => {
  const openings = {
    ...fixQuestion("o1"),
    kind: "openings",
    round: 0,
    options: [{ ...fixture.round1.options[0], id: "fence_1", label: "Add a low fence" }],
  };
  const first = await showRound(openings);
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("region", { name: "Fix round waiting for you" })).toHaveTextContent(
    "Openings: fences for the map's edge · 1 option",
  );

  const failed = { ...fixQuestion("q7"), options: [], problem: "failed", retry: "retry" };
  first.emit("question", failed, 3);
  fireEvent.keyDown(await screen.findByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  const pill = screen.getByRole("region", { name: "Fix round waiting for you" });
  expect(pill).toHaveTextContent("Fix round 1 of 4: Spawns");
  expect(pill).not.toHaveTextContent("option");
  expect(within(pill).getByRole("button", { name: "Show the round" })).toBeInTheDocument();
});

test("a second question opens its dialog even though the first was hidden", async () => {
  const es = await showRound();
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByRole("button", { name: "Show options" })).toBeInTheDocument();

  es.emit("question", { ...fixQuestion("q2"), round: 2, round_kind: "objective" }, 3);
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(screen.getByRole("dialog")).toHaveAccessibleName("Fix round 2 of 4: Objective");
  expect(screen.queryByRole("button", { name: "Show options" })).not.toBeInTheDocument();
});

test("Esc hides the round's dialog, and the keys 1-3 and S do nothing while the map is shown", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "approve" }, 1);
  es.emit("question", fixQuestion("q1"), 2);
  fireEvent.keyDown(await screen.findByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  press("s");
  press("1");
  expect(answers()).toHaveLength(0);

  fireEvent.click(screen.getByRole("button", { name: "Show options" }));
  await screen.findAllByTestId("fix-card");
  press("s");
  await waitFor(() => expect(answers()).toHaveLength(1));
  expect(JSON.parse(answers()[0][1].body)).toEqual({ interrupt_id: "q1", answer: "skip" });
});

test("Stop fixing waits for the round, then answers its question with stop and no dialog", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "propose_fixes" }, 1);
  es.emit("progress", fixProgress({}), 2);
  stopFixing();
  expect(screen.getByRole("button", { name: "Keep fixing" })).toBeInTheDocument();
  expect(answers()).toHaveLength(0);

  es.emit("stage_finished", { stage: "propose_fixes" }, 3);
  es.emit("stage_started", { stage: "approve" }, 4);
  es.emit("question", fixQuestion("q1"), 5);
  await waitFor(() => expect(answers()).toHaveLength(1));
  expect(JSON.parse(answers()[0][1].body)).toEqual({ interrupt_id: "q1", answer: "stop" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  // While the answer is on its way the stage says so instead of "Needs you".
  expect(card("Fix rounds")).toHaveTextContent("Stopping");
  expect(screen.queryByRole("button", { name: "Answer question" })).not.toBeInTheDocument();
  await waitFor(() => expect(sessionStorage.getItem("stop-fixing:r1")).toBeNull());
});

test("Keep fixing undoes the click, so the question is asked as usual", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "propose_fixes" }, 1);
  es.emit("progress", fixProgress({}), 2);
  stopFixing();
  expect(sessionStorage.getItem("stop-fixing:r1")).toBe("1");
  fireEvent.click(screen.getByRole("button", { name: "Keep fixing" }));
  expect(screen.getByRole("button", { name: "Stop fixing" })).toBeInTheDocument();
  expect(sessionStorage.getItem("stop-fixing:r1")).toBeNull();
  es.emit("question", fixQuestion("q1"), 3);
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(answers()).toHaveLength(0);
});

test("a Stop click survives a reload of the page", async () => {
  sessionStorage.setItem("stop-fixing:r1", "1");
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "propose_fixes" }, 1);
  es.emit("progress", fixProgress({}), 2);
  expect(screen.getByRole("button", { name: "Keep fixing" })).toBeInTheDocument();
  es.emit("question", fixQuestion("q1"), 3);
  await waitFor(() => expect(answers()).toHaveLength(1));
  expect(JSON.parse(answers()[0][1].body).answer).toBe("stop");
});

test("a refused stop answer (an old question replayed) keeps the click for the next reload", async () => {
  sessionStorage.setItem("stop-fixing:r1", "1");
  fetchMock.mockResolvedValue(new Response(JSON.stringify({ error: { code: "conflict", message: "old" } }), { status: 409 }));
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "propose_fixes" }, 1);
  es.emit("question", fixQuestion("old"), 2);
  await waitFor(() => expect(answers()).toHaveLength(1));
  await waitFor(() => expect(screen.getAllByTestId("fix-card")).toHaveLength(2));
  expect(sessionStorage.getItem("stop-fixing:r1")).toBe("1");
});

test("if the stop answer cannot be sent, the user answers the question and the click is forgotten", async () => {
  fetchMock.mockRejectedValueOnce(new TypeError("offline"));
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "propose_fixes" }, 1);
  es.emit("progress", fixProgress({}), 2);
  stopFixing();
  es.emit("question", fixQuestion("q1"), 3);
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(answers()).toHaveLength(1);

  // The user answers it themselves: the cards stay and show it is sending.
  fetchMock.mockReturnValueOnce(new Promise(() => {}));
  fireEvent.click(screen.getByRole("button", { name: "Skip this round" }));
  await waitFor(() => expect(answers()).toHaveLength(2));
  expect(JSON.parse(answers()[1][1].body)).toEqual({ interrupt_id: "q1", answer: "skip" });
  expect(screen.getAllByTestId("fix-card")).toHaveLength(2);

  // The next round is not stopped by the old click.
  es.emit("stage_started", { stage: "propose_fixes" }, 4);
  es.emit("progress", fixProgress({ round: 2 }), 5);
  expect(screen.getByRole("button", { name: "Stop fixing" })).toBeInTheDocument();
  es.emit("question", fixQuestion("q2"), 6);
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(answers()).toHaveLength(2);
});

// A reload opens a new connection that replays the run from its first event.
function replay(question: unknown) {
  const es = source();
  es.emit("stage_started", { stage: "propose_fixes" }, 1);
  es.emit("progress", fixProgress({}), 2);
  es.emit("stage_finished", { stage: "propose_fixes" }, 3);
  es.emit("stage_started", { stage: "approve" }, 4);
  es.emit("question", question, 5);
}

test("a pending approval comes back after a reload, and approving answers the same question", async () => {
  const first = render(<RunView runId="r1" />);
  replay(fixQuestion("q1"));
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  first.unmount();

  render(<RunView runId="r1" />);
  expect(FakeEventSource.instances).toHaveLength(2);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  replay(fixQuestion("q1"));
  const cards = await screen.findAllByTestId("fix-card");
  expect(cards).toHaveLength(2);
  expect(screen.getByRole("button", { name: "Skip this round" })).toBeInTheDocument();
  fireEvent.click(within(cards[1]).getByRole("button", { name: "Approve" }));
  await waitFor(() => expect(answers()).toHaveLength(1));
  expect(JSON.parse(answers()[0][1].body)).toEqual({ interrupt_id: "q1", answer: "move_spawn_a" });
});

test("a round that could not finish also comes back after a reload, with Try again", async () => {
  const failed = { ...fixQuestion("q7"), options: [], problem: "failed", retry: "retry", question: "This round couldn't finish" };
  const first = render(<RunView runId="r1" />);
  replay(failed);
  expect(await screen.findByText("This round couldn't finish")).toBeInTheDocument();
  first.unmount();

  render(<RunView runId="r1" />);
  replay(failed);
  expect(await screen.findByText("This round couldn't finish")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(answers()).toHaveLength(1));
  expect(JSON.parse(answers()[0][1].body)).toEqual({ interrupt_id: "q7", answer: "retry" });
});

test("a question that was answered before the reload is not asked again", async () => {
  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "approve" }, 1);
  es.emit("question", fixQuestion("q1"), 2);
  es.emit("stage_started", { stage: "apply" }, 3);
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.queryAllByTestId("fix-card")).toHaveLength(0);
});

// The editor opened while round 1 is proposed (version 1), with one wall drawn; the approval then arrives.
async function editWhileAsked() {
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
  });
  const layout = {
    version: 1,
    size_m: [80, 60],
    walls: [{ a: [0, 0], b: [10, 0] }],
    covers: [],
    markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
  };
  const server = { run: { id: "r1", layout, versions: [{ version: 1, stage: "read", note: "as read" }] } };
  fetchMock.mockReset().mockImplementation(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/layout") || url.endsWith("/answer")) return new Response(JSON.stringify(server.run), { status: 202 });
    if (init?.method === "POST") return new Response(JSON.stringify({ passed: true, rules: [] }));
    if (url.endsWith("/runs/r1")) return new Response(JSON.stringify(server.run));
    return new Response(JSON.stringify({ error: { code: "not_ready", message: "no" } }), { status: 404 });
  });
  const drawWall = () => {
    fireEvent.click(screen.getByRole("button", { name: "Wall" }));
    for (const [x, y] of [[50, 40], [60, 40]]) {
      const at = { clientX: (x + 2) * 10, clientY: (y + 2) * 10, button: 0, pointerId: 1 };
      fireEvent.pointerDown(screen.getByTestId("map-editor-canvas"), at);
      fireEvent.pointerUp(screen.getByTestId("map-editor-canvas"), at);
    }
  };

  render(<RunView runId="r1" />);
  const es = source();
  es.emit("stage_started", { stage: "read" }, 1);
  es.emit("stage_finished", { stage: "read" }, 2);
  es.emit("stage_started", { stage: "propose_fixes" }, 3);
  fireEvent.click(await screen.findByRole("button", { name: "Edit map" }));
  drawWall();
  expect(saveButton()).toBeDisabled(); // the run is running: the server would refuse
  expect(saveButton()).toHaveAccessibleDescription("Save once the run has finished or stopped");

  es.emit("question", fixQuestion("q1"), 4);
  fireEvent.keyDown(await screen.findByRole("dialog"), { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(saveButton()).toBeDisabled();
  expect(saveButton()).toHaveAccessibleDescription("Approve or skip the round first");
  fireEvent.click(saveButton());
  fireEvent.keyDown(window, { key: "s", ctrlKey: true });
  expect(saves()).toHaveLength(0);
  fireEvent.click(screen.getByRole("button", { name: "Answer question" }));
  return { es, server, drawWall };
}

const saves = () => fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/layout"));
const saveButton = () => screen.getByRole("button", { name: "Save and re-check" });
const finishedRun = { status: "done", cost_usd: 0 };

test("with the editor open the round's cards have no Show on map (the pill is covered), and the strip's Answer question reopens them", async () => {
  await editWhileAsked();
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(screen.getByRole("button", { name: "Hide to see the map" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Show on map" })).not.toBeInTheDocument();
  // Hide, then bring it back from the strip: still the plain cards, nothing kept on the map.
  fireEvent.click(screen.getByRole("button", { name: "Hide to see the map" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  fireEvent.click(screen.getByRole("button", { name: "Answer question" }));
  expect(await screen.findAllByTestId("fix-card")).toHaveLength(2);
  expect(shownOnMap()).toBe("");
});

test("skip with the editor open: Save stays off while the run goes on, then saves on the same version", async () => {
  const { es } = await editWhileAsked();
  fireEvent.click(await screen.findByRole("button", { name: "Skip this round" }));
  await waitFor(() => expect(answers()).toHaveLength(1));
  es.emit("stage_started", { stage: "propose_fixes" }, 5); // answered, but the run is still running
  expect(saveButton()).toBeDisabled();
  expect(saveButton()).toHaveAccessibleDescription("Save once the run has finished or stopped");
  es.emit("finished", finishedRun, 6);
  await waitFor(() => expect(saveButton()).toBeEnabled());
  fireEvent.click(saveButton());
  await waitFor(() => expect(saves()).toHaveLength(1));
  expect(JSON.parse(String(saves()[0][1]!.body)).base_version).toBe(1);
  await waitFor(() => expect(FakeEventSource.instances).toHaveLength(2)); // saved: the stream opens again
  vi.restoreAllMocks();
});

test("approve with the editor open: once the fix lands, the edits stay visible but can't be saved; the new version can", async () => {
  const { es, server, drawWall } = await editWhileAsked();
  fireEvent.click((await screen.findAllByRole("button", { name: "Approve" }))[0]);
  await waitFor(() => expect(answers()).toHaveLength(1));
  es.emit("stage_started", { stage: "apply" }, 5);
  expect(saveButton()).toBeDisabled();
  expect(saveButton()).toHaveAccessibleDescription("Save once the run has finished or stopped");

  server.run = {
    ...server.run,
    layout: { ...server.run.layout, version: 2, markers: { ...server.run.layout.markers, objective: [40, 29] } },
    versions: [...server.run.versions, { version: 2, stage: "apply", note: "Round 1: Move X" }],
  };
  es.emit("stage_finished", { stage: "apply" }, 6);
  expect(await screen.findByText("A fix was applied", { exact: false })).toBeInTheDocument();
  es.emit("finished", finishedRun, 7);
  expect(saveButton()).toBeDisabled(); // the run is done, but the editor is on version 1
  expect(saveButton()).toHaveAccessibleDescription("The map changed since you opened the editor");
  fireEvent.keyDown(window, { key: "s", ctrlKey: true });
  expect(screen.getAllByTestId("map-editor-canvas")).toHaveLength(1); // the edits are still on screen
  expect(saves()).toHaveLength(0);

  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  fireEvent.click(screen.getByRole("button", { name: "Discard" }));
  fireEvent.click(await screen.findByRole("button", { name: "Edit map" }));
  expect(screen.queryByText("A fix was applied", { exact: false })).not.toBeInTheDocument();
  drawWall();
  await waitFor(() => expect(saveButton()).toBeEnabled());
  fireEvent.click(saveButton());
  await waitFor(() => expect(saves()).toHaveLength(1));
  expect(JSON.parse(String(saves()[0][1]!.body)).base_version).toBe(2);
  await waitFor(() => expect(FakeEventSource.instances).toHaveLength(2)); // saved: the stream opens again
  vi.restoreAllMocks();
});

test("saving an edit opens the stream again, and the new pass shows on the timeline", async () => {
  // The canvas shows -2..82 by -2..62 m across 840 x 640 px: 10 px per metre.
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({
    left: 0, top: 0, width: 840, height: 640, right: 840, bottom: 640, x: 0, y: 0, toJSON: () => ({}),
  });
  const layout = {
    version: 1,
    size_m: [80, 60],
    walls: [{ a: [0, 0], b: [10, 0] }],
    covers: [],
    markers: { spawn_a: [18, 26], spawn_b: [47, 19], objective: [44, 29] },
  };
  const run = { id: "r1", layout, versions: [{ version: 1, stage: "read", note: "as read" }] };
  fetchMock.mockReset().mockImplementation(async (url: string, init?: RequestInit) => {
    if (url.endsWith("/layout")) return new Response(JSON.stringify(run), { status: 202 });
    if (init?.method === "POST") return new Response(JSON.stringify({ passed: true, rules: [] }));
    if (url.endsWith("/runs/r1")) return new Response(JSON.stringify(run));
    return new Response(JSON.stringify({ error: { code: "not_ready", message: "no" } }), { status: 404 });
  });

  render(<RunView runId="r1" />);
  const first = source();
  const finishedRun = { status: "done", cost_usd: 0 };
  first.emit("stage_started", { stage: "read" }, 1);
  first.emit("stage_finished", { stage: "read" }, 2);
  first.emit("stage_started", { stage: "check" }, 3);
  first.emit("stage_finished", { stage: "check" }, 4);
  first.emit("finished", finishedRun, 5);
  expect(card("Check")).toHaveAttribute("data-status", "done");

  fireEvent.click(await screen.findByRole("button", { name: "Edit map" }));
  fireEvent.click(screen.getByRole("button", { name: "Wall" }));
  for (const [x, y] of [[50, 40], [60, 40]]) {
    const at = { clientX: (x + 2) * 10, clientY: (y + 2) * 10, button: 0, pointerId: 1 };
    fireEvent.pointerDown(screen.getByTestId("map-editor-canvas"), at);
    fireEvent.pointerUp(screen.getByTestId("map-editor-canvas"), at);
  }
  fireEvent.click(screen.getByRole("button", { name: "Save and re-check" }));

  await waitFor(() => expect(FakeEventSource.instances).toHaveLength(2));
  const second = source();
  expect(second).not.toBe(first);
  // The server replays the log; what the page already shows is dropped, and the new pass follows.
  second.emit("stage_started", { stage: "read" }, 1);
  second.emit("edited", { version: 2 }, 6);
  second.emit("stage_started", { stage: "check" }, 7);
  expect(card("Check")).toHaveAttribute("data-status", "running");
  expect(card("Read")).toHaveAttribute("data-status", "done");
  expect(card("Playtest")).toHaveAttribute("data-status", "not_started");
  vi.restoreAllMocks();
});
