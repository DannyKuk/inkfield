import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { FixRoundQuestion } from "@/lib/api";
import fixture from "@/lib/fix-round.fixture.json";
import { Dialog, DialogContent } from "@/components/ui/dialog";
import { ChangeMap } from "./change-map";
import { FixRoundCards } from "./fix-round-cards";
import { QuestionDialog } from "./question-dialog";

const round1 = fixture.round1 as unknown as FixRoundQuestion;
const round3 = fixture.round3 as unknown as FixRoundQuestion;
const check = { layout_version: 1, passed: false, rules: fixture.rules };

const fetchMock = vi.fn(async () => new Response(JSON.stringify(check), { status: 200 }));
beforeEach(() => {
  fetchMock.mockClear();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

function show(question: FixRoundQuestion, props: { sending?: boolean; failed?: boolean; runId?: string } = {}) {
  const onAnswer = vi.fn();
  render(
    <Dialog open>
      <DialogContent>
        <FixRoundCards
          question={question}
          runId={props.runId}
          sending={props.sending ?? false}
          failed={props.failed ?? false}
          onAnswer={onAnswer}
        />
      </DialogContent>
    </Dialog>,
  );
  return onAnswer;
}

const cards = () => screen.getAllByTestId("fix-card");

test("header, what still fails and the escalation line", () => {
  show(round1);
  expect(screen.getByText("Fix round 1 of 4: Spawns")).toBeInTheDocument();
  expect(screen.getByText(/Rules 3 and 12 still fail\./)).toBeInTheDocument();
  expect(screen.getByRole("alert")).toHaveTextContent(round1.escalation);
});

test("one card per option with both win rates, kills near X, cost, fixes and the reason", () => {
  show(round1);
  expect(cards()).toHaveLength(2);
  const [first, second] = cards().map((card) => within(card));
  expect(first.getByText("Option 1: Move spawn B 4 m up")).toBeInTheDocument();
  expect(first.getByText("52.0% (48.0-56.0%)")).toBeInTheDocument();
  expect(first.getByText("49.0% (45.0-53.0%)")).toBeInTheDocument();
  expect(first.getByText("38%")).toBeInTheDocument();
  expect(first.getByText("2")).toBeInTheDocument();
  expect(first.getByText("Rule 3")).toBeInTheDocument();
  expect(first.queryByText("Rule 12")).not.toBeInTheDocument();
  expect(first.getByText(round1.options[0].reason)).toBeInTheDocument();
  // The cost is shown as sent, not rounded.
  expect(second.getByText("2.25")).toBeInTheDocument();
  expect(second.getByText("Rule 12")).toBeInTheDocument();
});

test("every card has a before and an after map", () => {
  show(round1);
  for (const card of cards()) expect(within(card).getAllByTestId("map-2d")).toHaveLength(2);
});

test("cards sit side by side from md and stack below it", () => {
  show(round1);
  expect(cards()[0].closest("ul")).toHaveClass("md:grid-cols-2", "grid");
});

test("three options sit in three columns", () => {
  const three = { ...round1, options: [...round1.options, { ...round1.options[0], id: "third", label: "Move spawn B 2 m down" }] };
  show(three);
  expect(cards()).toHaveLength(3);
  expect(cards()[0].closest("ul")).toHaveClass("md:grid-cols-3");
});

test("one good option is one card in one column, with the keys hint for 1", () => {
  const onAnswer = show({ ...round1, options: [round1.options[0]] });
  expect(cards()).toHaveLength(1);
  expect(cards()[0].closest("ul")).toHaveClass("md:grid-cols-1");
  expect(screen.getByText(/Keys: 1 to pick an option/)).toBeInTheDocument();
  fireEvent.click(within(cards()[0]).getByRole("button", { name: "Approve" }));
  expect(onAnswer).toHaveBeenCalledWith(round1.options[0].id);
});

test("a rule id shows the rule's name from the run's check", async () => {
  show(round1, { runId: "r1" });
  await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  const chip = within(cards()[0]).getByText("Rule 3");
  await waitFor(() => {
    fireEvent.focus(chip);
    expect(document.querySelector('[data-slot="tooltip-content"]')).toHaveTextContent("Rule 3: No spawn camping");
  });
});

test("the bots' goal rule has a name without the check", async () => {
  show(round1);
  fireEvent.focus(within(cards()[1]).getByText("Rule 12"));
  await waitFor(() =>
    expect(document.querySelector('[data-slot="tooltip-content"]')).toHaveTextContent("Rule 12: Bots say fair"),
  );
});

test("the change cost explains itself on hover", async () => {
  show(round1);
  fireEvent.focus(within(cards()[0]).getByText("2"));
  await waitFor(() =>
    expect(document.querySelector('[data-slot="tooltip-content"]')).toHaveTextContent("How big the change is"),
  );
});

test("Approve sends that option's id and does not enlarge the card", () => {
  const onAnswer = show(round1);
  fireEvent.click(within(cards()[1]).getByRole("button", { name: "Approve" }));
  expect(onAnswer).toHaveBeenCalledWith("move_spawn_a");
  expect(screen.queryByRole("dialog", { name: "Move spawn A 5 m left" })).not.toBeInTheDocument();
});

test("clicking a card enlarges it: both maps large, the numbers, and Approve", () => {
  const onAnswer = show(round1);
  fireEvent.click(within(cards()[0]).getByText("Option 1: Move spawn B 4 m up"));
  const big = screen.getByRole("dialog", { name: "Move spawn B 4 m up" });
  expect(within(big).getAllByTestId("map-2d")).toHaveLength(2);
  expect(within(big).getByText("52.0% (48.0-56.0%)")).toBeInTheDocument();
  fireEvent.click(within(big).getByRole("button", { name: "Approve" }));
  expect(onAnswer).toHaveBeenCalledWith("move_spawn_b");
});

test("the map button enlarges for the keyboard, and Close brings the cards back", async () => {
  show(round1);
  fireEvent.click(screen.getByRole("button", { name: "Enlarge option 2" }));
  const big = screen.getByRole("dialog", { name: "Move spawn A 5 m left" });
  fireEvent.click(within(big).getByRole("button", { name: "Close" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Move spawn A 5 m left" })).not.toBeInTheDocument());
  expect(cards()).toHaveLength(2);
});

test("Skip sends the question's skip id", () => {
  const onAnswer = show(round1);
  fireEvent.click(screen.getByRole("button", { name: "Skip this round" }));
  expect(onAnswer.mock.calls).toEqual([[round1.skip]]);
});

test("Stop fixing asks first; confirming sends the stop id, Cancel sends nothing", async () => {
  const onAnswer = show(round1);
  fireEvent.click(screen.getByRole("button", { name: "Stop fixing" }));
  const ask = screen.getByRole("dialog", { name: "Keep the map as it is now?" });
  expect(onAnswer).not.toHaveBeenCalled();
  fireEvent.click(within(ask).getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Keep the map as it is now?" })).not.toBeInTheDocument());
  expect(onAnswer).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Stop fixing" }));
  fireEvent.click(screen.getByRole("button", { name: "Keep map and stop" }));
  expect(onAnswer.mock.calls).toEqual([[round1.stop]]);
});

test("while sending, every button is disabled", () => {
  show(round1, { sending: true });
  for (const button of screen.getAllByRole("button", { name: /Approve|Skip|Stop/ })) expect(button).toBeDisabled();
});

test("a failed send says so", () => {
  show(round1, { failed: true });
  expect(screen.getByText("Couldn't send your answer. Try again.")).toBeInTheDocument();
});

const failedRound = {
  ...round1,
  options: [],
  problem: "failed" as const,
  retry: "retry",
  question: "This round couldn't finish",
};
const noSafe = { ...round1, options: [], problem: "no_safe_change" as const, retry: null, question: "No safe change found in this round" };

test("a round that could not finish says so, keeps the map, and offers Try again and Skip", () => {
  const onAnswer = show(failedRound);
  expect(screen.queryAllByTestId("fix-card")).toHaveLength(0);
  expect(screen.getByText("This round couldn't finish")).toBeInTheDocument();
  expect(screen.getByText(/The map stays as it was\./)).toBeInTheDocument();
  expect(screen.queryByText(/Nothing changes until you approve/)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Stop fixing" })).not.toBeInTheDocument();
  expect(screen.queryByText(/Keys:/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  fireEvent.click(screen.getByRole("button", { name: "Skip this round" }));
  expect(onAnswer.mock.calls).toEqual([["retry"], [round1.skip]]);
});

test("no safe change offers Skip only", () => {
  const onAnswer = show(noSafe);
  expect(screen.getByText("No safe change found in this round")).toBeInTheDocument();
  expect(screen.getByText(/The map stays as it was\./)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Stop fixing" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Skip this round" }));
  expect(onAnswer).toHaveBeenCalledWith(round1.skip);
});

test("the escalation line shows above the cards and above the problem", () => {
  show(round1);
  const note = screen.getByText(round1.escalation);
  expect(note.compareDocumentPosition(cards()[0]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  cleanup();
  show(failedRound);
  const problem = screen.getByText("This round couldn't finish");
  expect(screen.getByText(round1.escalation).compareDocumentPosition(problem) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

// Keys. jsdom does not turn Enter into a click, so Enter is checked as focus on Approve (the native click).
const press = (key: string, init: KeyboardEventInit = {}) => fireEvent.keyDown(document.body, { key, ...init });

test("a number picks that option and focuses its Approve; Enter there approves (native click)", () => {
  const onAnswer = show(round1);
  press("2");
  const approve = within(cards()[1]).getByRole("button", { name: /Approve/ });
  expect(cards()[1]).toHaveAttribute("data-selected", "true");
  expect(cards()[0]).toHaveAttribute("data-selected", "false");
  expect(approve).toHaveFocus();
  expect(onAnswer).not.toHaveBeenCalled(); // picking never approves
  approve.click(); // what Enter does on a focused button
  expect(onAnswer).toHaveBeenCalledWith("move_spawn_a");
});

test("the pick goes when focus leaves Approve, so no ring or Enter hint promises a wrong Enter", () => {
  const onAnswer = show(round1);
  press("2");
  expect(cards()[1]).toHaveAttribute("data-selected", "true");
  act(() => screen.getByRole("button", { name: /Skip this round/ }).focus());
  expect(cards()[1]).toHaveAttribute("data-selected", "false");
  expect(within(cards()[1]).queryByText("Enter")).not.toBeInTheDocument();
  expect(within(cards()[1]).getByRole("button", { name: "Approve" })).not.toHaveAttribute("aria-keyshortcuts");
  expect(onAnswer).not.toHaveBeenCalled();
});

test("picking another option moves the pick; Enter (the focused Approve's click) still approves", () => {
  const onAnswer = show(round1);
  press("1");
  press("2");
  expect(cards()[0]).toHaveAttribute("data-selected", "false");
  expect(cards()[1]).toHaveAttribute("data-selected", "true");
  within(cards()[1]).getByRole("button", { name: /Approve/ }).click();
  expect(onAnswer).toHaveBeenCalledWith("move_spawn_a");
});

test("S skips; a number past the last option and modified keys do nothing", () => {
  const onAnswer = show(round1);
  press("3");
  press("s", { ctrlKey: true });
  press("s", { metaKey: true });
  press("s", { repeat: true });
  expect(onAnswer).not.toHaveBeenCalled();
  expect(cards().every((c) => c.getAttribute("data-selected") === "false")).toBe(true);
  press("S");
  expect(onAnswer.mock.calls).toEqual([[round1.skip]]);
});

test("keys are ignored while typing, while sending, and while a dialog is open", async () => {
  const onAnswer = show(round1);
  const field = document.createElement("input");
  document.body.append(field);
  fireEvent.keyDown(field, { key: "s" });
  field.remove();
  expect(onAnswer).not.toHaveBeenCalled();

  fireEvent.click(screen.getByRole("button", { name: "Enlarge option 1" }));
  press("s");
  press("2");
  expect(onAnswer).not.toHaveBeenCalled();
  fireEvent.click(within(screen.getByRole("dialog", { name: "Move spawn B 4 m up" })).getByRole("button", { name: "Close" }));
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Move spawn B 4 m up" })).not.toBeInTheDocument());

  fireEvent.click(screen.getByRole("button", { name: "Stop fixing" }));
  press("s");
  expect(onAnswer).not.toHaveBeenCalled();
});

test("while sending, keys do nothing", () => {
  const onAnswer = show(round1, { sending: true });
  press("s");
  press("1");
  expect(onAnswer).not.toHaveBeenCalled();
});

test("in a problem state only S works", () => {
  const onAnswer = show(failedRound);
  press("1");
  expect(onAnswer).not.toHaveBeenCalled();
  press("s");
  expect(onAnswer).toHaveBeenCalledWith(round1.skip);
});

test("the shortcut hints show; Skip announces its key", () => {
  show(round1);
  expect(screen.getByText(/Keys: 1-2 to pick an option, Enter to approve it, S to skip this round/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Skip this round" })).toHaveAttribute("aria-keyshortcuts", "S");
  press("1");
  expect(within(cards()[0]).getByText("Enter")).toBeInTheDocument();
});

test("the keys stop when the question dialog is hidden", async () => {
  const onAnswer = vi.fn();
  const { rerender } = render(
    <QuestionDialog question={round1} open onOpenChange={() => {}} sending={false} failed={false} onAnswer={onAnswer} />,
  );
  rerender(
    <QuestionDialog question={round1} open={false} onOpenChange={() => {}} sending={false} failed={false} onAnswer={onAnswer} />,
  );
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  press("s");
  expect(onAnswer).not.toHaveBeenCalled();
});

test("unknown null numbers read as not measured", () => {
  const [first] = round1.options;
  const blank = {
    ...round1,
    options: [{ ...first, kills_near_x: null, normal: { a_win_rate: null, a_win_ci95: null }, fixes: [] }],
  };
  show(blank);
  expect(screen.getByText("not measured")).toBeInTheDocument();
  expect(screen.getByText("no decided rounds")).toBeInTheDocument();
  expect(screen.getByText("no rule")).toBeInTheDocument();
});

// The change outline on the maps.
const kinds = (root: ParentNode, name: string) => root.querySelectorAll(`[data-kind="${name}"]`);

test("a moved spawn: before rings the old spot, after fades it and rings the new one", () => {
  const { before, after } = round1.options[0];
  const [fromX, fromY] = before.markers.spawn_b;
  const [toX] = after.markers.spawn_b;
  const { container } = render(
    <>
      <ChangeMap view="before" before={before} after={after} />
      <ChangeMap view="after" before={before} after={after} />
    </>,
  );
  const [now, later] = Array.from(container.querySelectorAll('[data-testid="change-outline"]'));
  expect(kinds(now, "ghost-marker")).toHaveLength(0);
  expect(kinds(now, "change-ring")[0]).toHaveAttribute("cx", String(fromX));
  expect(kinds(now, "change-ring")[0]).toHaveAttribute("cy", String(fromY));
  expect(kinds(later, "ghost-marker")).toHaveLength(1);
  expect(kinds(later, "ghost-marker")[0].querySelector("circle")).toHaveAttribute("cx", String(fromX));
  expect(kinds(later, "change-ring")[0]).toHaveAttribute("cx", String(toX));
});

test("an added cover is outlined after and not before", () => {
  const { before, after } = round3.options[0];
  const { container } = render(
    <>
      <ChangeMap view="before" before={before} after={after} />
      <ChangeMap view="after" before={before} after={after} />
    </>,
  );
  const [now, later] = Array.from(container.querySelectorAll('[data-testid="change-outline"]'));
  expect(kinds(now, "change-cover")).toHaveLength(0);
  expect(kinds(later, "change-cover")).toHaveLength(1);
});

test("a removed wall is outlined before and left as a faded ghost after", () => {
  const { before, after } = round1.options[0];
  const without = { ...after, walls: after.walls.slice(1) };
  const { container } = render(
    <>
      <ChangeMap view="before" before={before} after={without} />
      <ChangeMap view="after" before={before} after={without} />
    </>,
  );
  const [now, later] = Array.from(container.querySelectorAll('[data-testid="change-outline"]'));
  expect(kinds(now, "change-wall")).toHaveLength(1);
  expect(kinds(later, "change-wall")).toHaveLength(0);
  expect(later.querySelectorAll('[data-kind="ghost-removed"] line')).toHaveLength(1);
});

test("a failed send from the enlarged dialog shows the error there too", () => {
  show(round1, { failed: true });
  fireEvent.click(screen.getByRole("button", { name: "Enlarge option 1" }));
  const big = screen.getByRole("dialog", { name: "Move spawn B 4 m up" });
  expect(within(big).getByText("Couldn't send your answer. Try again.")).toBeInTheDocument();
});

test("the cost is rounded for display, not printed raw", () => {
  const odd = { ...round1, options: [{ ...round1.options[0], cost: 2.3939514267574 }] };
  show(odd);
  expect(screen.getByText("2.39")).toBeInTheDocument();
});

test("a check that cannot be fetched leaves plain rule ids on the tips", async () => {
  fetchMock.mockRejectedValueOnce(new Error("offline"));
  show(round1, { runId: "r1" });
  await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  fireEvent.focus(within(cards()[0]).getByText("Rule 3"));
  await waitFor(() => expect(document.querySelector('[data-slot="tooltip-content"]')).toHaveTextContent(/^Rule 3$/));
});

test("clicking a rule or cost chip does not enlarge the card", () => {
  show(round1);
  fireEvent.click(within(cards()[0]).getByText("Rule 3"));
  fireEvent.click(within(cards()[0]).getByText("2"));
  expect(screen.queryByRole("dialog", { name: "Move spawn B 4 m up" })).not.toBeInTheDocument();
});

test("Esc closes only the enlarged dialog; the question dialog stays open", async () => {
  const onOpenChange = vi.fn();
  render(
    <QuestionDialog question={round1} open onOpenChange={onOpenChange} sending={false} failed={false} onAnswer={() => {}} />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Enlarge option 1" }));
  expect(screen.getByRole("dialog", { name: "Move spawn B 4 m up" })).toBeInTheDocument();
  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await waitFor(() => expect(screen.queryByRole("dialog", { name: "Move spawn B 4 m up" })).not.toBeInTheDocument());
  expect(screen.getByText("Fix round 1 of 4: Spawns")).toBeInTheDocument();
  expect(onOpenChange).not.toHaveBeenCalled();
});

// A round-4 change: one wall opened into two pieces with a 3 m gap.
test("an opened gap reads as a gap: the pieces are outlined at wall width and the ghost stays out of the gap", () => {
  const { before } = round1.options[0];
  const wall = { a: [10, 0] as [number, number], b: [10, 20] as [number, number] };
  const pieces = [{ a: [10, 0] as [number, number], b: [10, 8] as [number, number] }, { a: [10, 11] as [number, number], b: [10, 20] as [number, number] }];
  const was = { ...before, walls: [...before.walls, wall] };
  const now = { ...before, walls: [...before.walls, ...pieces] };
  const { container } = render(<ChangeMap view="after" before={was} after={now} />);
  const out = container.querySelector('[data-testid="change-outline"]')!;
  const added = kinds(out, "change-wall");
  expect(added).toHaveLength(2);
  for (const line of Array.from(added)) {
    expect(line).toHaveAttribute("stroke-linecap", "butt");
    expect(Number(line.getAttribute("stroke-width"))).toBeLessThan(2);
  }
  const ghost = kinds(out, "ghost-wall");
  expect(ghost).toHaveLength(1);
  expect(Number(ghost[0].getAttribute("y1"))).toBeCloseTo(8);
  expect(Number(ghost[0].getAttribute("y2"))).toBeCloseTo(11);
});
