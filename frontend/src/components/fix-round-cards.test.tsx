import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import type { FixRoundQuestion, OpeningsQuestion, Question } from "@/lib/api";
import fixture from "@/lib/fix-round.fixture.json";
import { hasCards } from "@/lib/question";
import { cardLanes } from "@/lib/fix-round";
import { ChangeMap } from "./change-map";
import { FixRoundCards } from "./fix-round-cards";

const round1 = fixture.round1 as unknown as FixRoundQuestion;
const round3 = fixture.round3 as unknown as FixRoundQuestion;
const rules = [
  ...fixture.rules,
  { id: 8, name: "No extreme sightlines", kind: "suggest", explanation: "The walk from B to X is long.", location: [[10, 4], [50, 4]] },
];
const check = { layout_version: 1, passed: false, rules };

const fetchMock = vi.fn(async () => new Response(JSON.stringify(check), { status: 200 }));
beforeEach(() => {
  fetchMock.mockClear();
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => vi.unstubAllGlobals());

function show(question: FixRoundQuestion | OpeningsQuestion, props: { sending?: boolean; failed?: boolean; runId?: string } = {}) {
  const onAnswer = vi.fn();
  render(
    <FixRoundCards
      question={question}
      runId={props.runId}
      sending={props.sending ?? false}
      failed={props.failed ?? false}
      onAnswer={onAnswer}
    />,
  );
  return onAnswer;
}

const cards = () => screen.getAllByTestId("fix-card");
const tip = () => document.querySelector('[data-slot="tooltip-content"]');

test("the cards are a sheet with the round's title; the rules that still fail are chips", () => {
  show(round1);
  expect(screen.getByRole("heading", { name: "Fix round 1 of 4: Spawns" })).toBeInTheDocument();
  const failing = within(screen.getByRole("list", { name: "Rules that still fail" })).getAllByRole("listitem");
  expect(failing.map((li) => li.textContent)).toEqual(["Rule 3", "12 Bots say fair"]);
  expect(screen.queryByText(/still fail\./)).not.toBeInTheDocument(); // no paragraph of them
  expect(screen.getByRole("alert")).toHaveTextContent(round1.escalation);
});

test("a failing rule's chip explains itself on hover, with the check's words", async () => {
  show(round1, { runId: "r1" });
  await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  const list = screen.getByRole("list", { name: "Rules that still fail" });
  await waitFor(() => expect(list.querySelector('[data-rule="3"]')).toHaveTextContent("3 No spawn camping"));
  fireEvent.focus(list.querySelector('[data-rule="3"]')!);
  await waitFor(() => expect(tip()).toHaveTextContent("Rule 3: No spawn camping"));
});

test("with onHide the sheet has a Hide to see the map button, and without it none", () => {
  const onHide = vi.fn();
  const { unmount } = render(
    <FixRoundCards question={round1} sending={false} failed={false} onAnswer={vi.fn()} onHide={onHide} />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Hide to see the map" }));
  expect(onHide).toHaveBeenCalledTimes(1);
  unmount();
  show(round1);
  expect(screen.queryByRole("button", { name: "Hide to see the map" })).not.toBeInTheDocument();
});

const campAtZero = "An enemy sees spawn A right from spawn B (needs 5.0 s)";

test("rule 3's sentence at 0 s shows as the server sends it in the escalation, the chip hover and the reason", async () => {
  expect(round1.escalation).toContain("in only 3.8 s"); // the fixture's own sentence is untouched
  const zero = {
    ...round1,
    escalation: `The map misses the goal: rule 3 still fails (${campAtZero}).`,
    options: [{ ...round1.options[0], reason: `Fixes it: ${campAtZero}.` }, round1.options[1]],
  };
  const withRule = { ...check, rules: [{ id: 3, name: "No spawn camping", kind: "must", explanation: `${campAtZero}.`, location: [] }] };
  fetchMock.mockResolvedValueOnce(new Response(JSON.stringify(withRule), { status: 200 }));
  show(zero, { runId: "r1" });
  expect(screen.getByRole("alert")).toHaveTextContent("An enemy sees spawn A right from spawn B");
  expect(screen.getByRole("alert")).not.toHaveTextContent("0.0 s");
  expect(cards()[0]).toHaveTextContent("Fixes it: An enemy sees spawn A right from spawn B (needs 5.0 s).");
  const list = screen.getByRole("list", { name: "Rules that still fail" });
  await waitFor(() => expect(list.querySelector('[data-rule="3"]')).toHaveTextContent("3 No spawn camping"));
  fireEvent.focus(list.querySelector('[data-rule="3"]')!);
  await waitFor(() => expect(tip()).toHaveTextContent("An enemy sees spawn A right from spawn B"));
  expect(tip()).not.toHaveTextContent("0.0 s");
});

test("one card per option with both win rates, kills near X, cost, fixes and the reason", () => {
  show(round1);
  expect(cards()).toHaveLength(2);
  const [first, second] = cards().map((card) => within(card));
  expect(first.getByRole("heading", { name: "Option 1: Move spawn B 4 m up" })).toBeInTheDocument();
  expect(first.getByText("52.0%")).toBeInTheDocument();
  expect(first.getByText("likely 48.0-56.0%")).toBeInTheDocument();
  expect(first.getByText("49.0%")).toBeInTheDocument();
  expect(first.getByText("38%")).toBeInTheDocument();
  expect(first.getByText("2")).toBeInTheDocument();
  expect(first.getByText("Rule 3")).toBeInTheDocument();
  expect(first.queryByText("Rule 12")).not.toBeInTheDocument();
  expect(first.getByText(round1.options[0].reason)).toBeInTheDocument();
  // The cost is shown as sent, not rounded.
  expect(second.getByText("2.25")).toBeInTheDocument();
  expect(cards()[1].querySelector('[data-rule="12"]')).toHaveTextContent("12 Bots say fair");
});

test("a card whose reason the server emptied shows no reason line", () => {
  show({ ...round1, options: [{ ...round1.options[0], reason: "" }, round1.options[1]] });
  expect(cards()[0].querySelector("p.ink-text")).toBeNull();
  expect(within(cards()[1]).getByText(round1.options[1].reason)).toBeInTheDocument();
});

test("win rates use the fairness bar: a word, the share and the likely range", () => {
  show(round1);
  const bars = cards()[0].querySelectorAll("[data-fairness]");
  expect(Array.from(bars).map((bar) => bar.getAttribute("data-fairness"))).toEqual(["Fair", "Fair"]);
  expect(within(cards()[0]).getByText("Team A wins")).toBeInTheDocument();
  expect(within(cards()[0]).getByText("Sides swapped")).toBeInTheDocument();
});

test("a card has one map with a Now and After switch, After first", () => {
  show(round1);
  for (const card of cards()) expect(within(card).getAllByTestId("map-2d")).toHaveLength(1);
  const card = within(cards()[0]);
  expect(card.getByRole("button", { name: "After" })).toHaveAttribute("aria-pressed", "true");
  expect(cards()[0].querySelector('[data-testid="change-outline"]')).toHaveAttribute("data-view", "after");
  fireEvent.click(card.getByRole("button", { name: "Now" }));
  expect(cards()[0].querySelector('[data-testid="change-outline"]')).toHaveAttribute("data-view", "before");
  expect(cards()[1].querySelector('[data-testid="change-outline"]')).toHaveAttribute("data-view", "after"); // each card on its own
});

test("the Now map draws the long sight line a fix is for", async () => {
  const sight = { ...round1, options: [{ ...round1.options[0], fixes: [8] }] };
  show(sight, { runId: "r1" });
  await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  fireEvent.click(screen.getByRole("button", { name: "Now" }));
  await waitFor(() => expect(kinds(cards()[0], "sight-line")).toHaveLength(1));
  expect(screen.getByText(/long sight line this fix blocks/)).toBeInTheDocument();
  expect(kinds(cards()[0], "sight-line")[0].querySelectorAll("circle")).toHaveLength(2); // its ends are mid-map
  fireEvent.click(screen.getByRole("button", { name: "After" }));
  expect(kinds(cards()[0], "sight-line")).toHaveLength(0);
});

test("the Now map draws the lines the question sends for this card: a sight line and the walks to X", () => {
  const lanes: FixRoundQuestion["lanes"] = [
    { rule: 2, kind: "sight", points: [[18.1, 25.9], [46.7, 18.7]], options: ["move_spawn_b"] },
    { rule: 11, kind: "walk", points: [[13, 34.7], [20, 25], [32.3, 19.9]], options: ["move_spawn_b"] },
    { rule: 11, kind: "walk", points: [[52.9, 10.5], [32.3, 19.9]], options: ["move_spawn_b"] },
    { rule: 5, kind: "sight", points: [[13, 34.7], [32.3, 19.9]], options: ["move_spawn_a"] },
  ];
  show({ ...round1, lanes });
  const first = within(cards()[0]);
  fireEvent.click(first.getByRole("button", { name: "Now" }));
  expect(kinds(cards()[0], "sight-line")).toHaveLength(1);
  expect(kinds(cards()[0], "walk-line")).toHaveLength(2);
  expect(kinds(cards()[0], "sight-line")[0]).toHaveAttribute("data-rule", "2");
  expect(kinds(cards()[0], "sight-line")[0].querySelectorAll("circle")).toHaveLength(0); // its ends are A and B
  expect(first.getByText("The dashed line is where the spawns see each other.")).toBeInTheDocument();
  expect(first.getByText("The dotted lines are the walks to X this fix evens out.")).toBeInTheDocument();
  expect(first.queryByText(/a spawn sees X/)).not.toBeInTheDocument(); // the other card's line
  fireEvent.click(first.getByRole("button", { name: "After" }));
  expect(kinds(cards()[0], "walk-line")).toHaveLength(0);
  expect(first.queryByText(/walks to X/)).not.toBeInTheDocument();
});

const today = {
  normal: { a_win_rate: 0.7, a_win_ci95: [0.66, 0.74] as [number, number] },
  swapped: { a_win_rate: 0.32, a_win_ci95: [0.28, 0.36] as [number, number] },
  spawn_a_win_rate: 0.69,
  kills_near_x: 0.31,
};

test("the failing rule 12 chip shows today's win share; a card's Fixes 12 chip does not", () => {
  show({ ...round1, today });
  const failing = screen.getByRole("list", { name: "Rules that still fail" });
  expect(failing.querySelector('[data-rule="12"]')).toHaveTextContent("12 Bots say fair · Bots: leans A, 69.0%");
  expect(cards()[1].querySelector('[data-rule="12"]')).toHaveTextContent(/^12 Bots say fair$/);
});

test("the kills hover says today's share when the question carries it", async () => {
  show({ ...round1, today });
  fireEvent.focus(within(cards()[0]).getByRole("button", { name: "About kills near X" }));
  await waitFor(() => expect(tip()).toHaveTextContent("Lower means X is less of a death trap. Today: 31%."));
});

test("a card shows the win rate over both arrangements now → after, counted like the rule 12 chip", () => {
  // The walkthrough's round 1: today 67.2% over both; the card's re-test pooled to 62.5%.
  const walk = { ...today, spawn_a_win_rate: 0.6721 };
  show({ ...round1, today: walk, options: [{ ...round1.options[0], spawn_a_win_rate: 0.6254 }, round1.options[1]] });
  const failing = screen.getByRole("list", { name: "Rules that still fail" });
  expect(failing.querySelector('[data-rule="12"]')).toHaveTextContent("Bots: leans A, 67.2%");
  expect(within(cards()[0]).getByTestId("over-both")).toHaveTextContent(
    "Over both arrangements A wins 67.2% → after the change A wins 62.5%",
  );
  // An older card without the pooled share has no such line.
  expect(within(cards()[1]).queryByTestId("over-both")).not.toBeInTheDocument();
});

test("over both arrangements without today's numbers shows the after share alone", () => {
  show({ ...round1, options: [{ ...round1.options[0], spawn_a_win_rate: 0.4 }] });
  expect(within(cards()[0]).getByTestId("over-both")).toHaveTextContent(/^Over both arrangements B wins 60\.0%$/);
});

test("Now shows the bots on the map as it is, After the card's re-test", () => {
  show({ ...round1, today });
  const card = within(cards()[0]);
  const shares = () => Array.from(cards()[0].querySelectorAll("[data-play] .tabular-nums.font-semibold")).map((n) => n.textContent);
  expect(shares()).toEqual(["52.0%", "49.0%"]);
  expect(card.getByText("38%")).toBeInTheDocument();
  fireEvent.click(card.getByRole("button", { name: "Now" }));
  expect(cards()[0].querySelector("[data-play]")).toHaveAttribute("data-play", "before");
  expect(shares()).toEqual(["70.0%", "32.0%"]);
  expect(card.getByText("31%")).toBeInTheDocument();
  expect(card.queryByText("38%")).not.toBeInTheDocument();
});

test("Now on a question without today's numbers says so instead of showing After's", () => {
  show(round1);
  const card = within(cards()[0]);
  fireEvent.click(card.getByRole("button", { name: "Now" }));
  expect(cards()[0].querySelector("[data-play]")).toBeNull();
  expect(card.getByText("This question has no bot numbers for the map as it is.")).toBeInTheDocument();
  expect(card.queryByText("52.0%")).not.toBeInTheDocument();
  expect(card.getByText("not sent")).toBeInTheDocument();
});

test("hovering or focusing a card previews its After on the model; leaving shows Now again", () => {
  const onPreview = vi.fn();
  const { unmount } = render(<FixRoundCards question={round1} sending={false} failed={false} onAnswer={vi.fn()} onPreview={onPreview} />);
  const last = () => onPreview.mock.calls.at(-1)?.[0];
  expect(last()).toBeNull();
  fireEvent.mouseEnter(cards()[1]);
  expect(last()).toEqual({ id: "move_spawn_a", label: round1.options[1].label, layout: round1.options[1].after, before: round1.options[1].before, actions: round1.options[1].actions });
  fireEvent.mouseLeave(cards()[1]);
  expect(last()).toBeNull();
  const approve = within(cards()[0]).getByRole("button", { name: /Approve/ });
  act(() => approve.focus());
  expect(last()?.id).toBe("move_spawn_b");
  const calls = onPreview.mock.calls.length;
  act(() => within(cards()[0]).getByRole("button", { name: "Now" }).focus()); // still on the same card
  expect(onPreview.mock.calls.length).toBe(calls);
  act(() => (document.activeElement as HTMLElement).blur());
  expect(last()).toBeNull();
  fireEvent.mouseEnter(cards()[0]);
  unmount(); // the question answered: the model goes back to the map as it is
  expect(last()).toBeNull();
});

test("a send forgets the focused card, so a failed send leaves the model on Now", () => {
  const onPreview = vi.fn();
  const props = { question: round1, onAnswer: vi.fn(), onPreview };
  const { rerender } = render(<FixRoundCards {...props} sending={false} failed={false} />);
  const last = () => onPreview.mock.calls.at(-1)?.[0];
  act(() => within(cards()[0]).getByRole("button", { name: /Approve/ }).focus());
  expect(last()?.id).toBe("move_spawn_b");
  rerender(<FixRoundCards {...props} sending failed={false} />); // Approve is disabled: no blur needed
  expect(last()).toBeNull();
  rerender(<FixRoundCards {...props} sending={false} failed />);
  expect(last()).toBeNull();
});

test("cards sit side by side from md and stack below it", () => {
  show(round1);
  expect(cards()[0].closest("ul")).toHaveAttribute("data-columns", "2");
  expect(cards()[0].closest("ul")).toHaveClass("grid");
});

test("the grid has one track per option and one or two are capped and centred", () => {
  for (const [n, track] of [[1, "md:grid-cols-[minmax(0,24rem)]"], [2, "md:grid-cols-[repeat(2,minmax(0,24rem))]"], [3, "md:grid-cols-3"]] as const) {
    cleanup();
    show({ ...round1, options: Array.from({ length: n }, (_, i) => ({ ...round1.options[i % round1.options.length], id: `o${i}` })) });
    const list = cards()[0].closest("ul")!;
    expect(list).toHaveAttribute("data-columns", String(n));
    expect(list.className).toContain(track);
    if (n < 3) expect(list.className).toContain("md:justify-center");
  }
});

test("three options sit in three columns", () => {
  const three = { ...round1, options: [...round1.options, { ...round1.options[0], id: "third", label: "Move spawn B 2 m down" }] };
  show(three);
  expect(cards()).toHaveLength(3);
  expect(cards()[0].closest("ul")).toHaveAttribute("data-columns", "3");
});

test("one good option is one card in one column, with the keys hint for 1", () => {
  const onAnswer = show({ ...round1, options: [round1.options[0]] });
  expect(cards()).toHaveLength(1);
  expect(cards()[0].closest("ul")).toHaveAttribute("data-columns", "1");
  expect(screen.getByText(/Keys: 1 to pick an option/)).toBeInTheDocument();
  fireEvent.click(within(cards()[0]).getByRole("button", { name: "Approve" }));
  expect(onAnswer).toHaveBeenCalledWith(round1.options[0].id);
});

test("the bots' goal rule has a name without the check", async () => {
  show(round1);
  const chip = cards()[1].querySelector('[data-rule="12"]')!;
  fireEvent.focus(chip);
  await waitFor(() => expect(tip()).toHaveTextContent("Rule 12: Bots say fair"));
});

test("the change cost and kills near X explain themselves on hover", async () => {
  show(round1);
  fireEvent.focus(within(cards()[0]).getByRole("button", { name: "About the change cost" }));
  await waitFor(() => expect(tip()).toHaveTextContent("How big the change is"));
  fireEvent.blur(within(cards()[0]).getByRole("button", { name: "About the change cost" }));
  fireEvent.focus(within(cards()[0]).getByRole("button", { name: "About kills near X" }));
  await waitFor(() => expect(tip()).toHaveTextContent("Share of all kills within 8 m of X"));
});

test("Approve sends that option's id", () => {
  const onAnswer = show(round1);
  fireEvent.click(within(cards()[1]).getByRole("button", { name: "Approve" }));
  expect(onAnswer).toHaveBeenCalledWith("move_spawn_a");
});

test("clicking a card does not open anything: there is no enlarged view", () => {
  show(round1);
  fireEvent.click(within(cards()[0]).getByRole("heading", { name: /Option 1/ }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Enlarge/ })).not.toBeInTheDocument();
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
  expect(screen.getByText("the map stays as it was")).toBeInTheDocument();
  expect(screen.queryByText(/Nothing on your map changes until you approve/)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Stop fixing" })).not.toBeInTheDocument();
  expect(screen.queryByText(/Keys:/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  fireEvent.click(screen.getByRole("button", { name: "Skip this round" }));
  expect(onAnswer.mock.calls).toEqual([["retry"], [round1.skip]]);
});

test("a stub failed round is marked as a sample, a real one keeps its text", () => {
  const sample = "No model call failed. This stub round is made to fail once so the screen can be shown; Try again gives the cards.";
  show({ ...failedRound, question: "Sample: this stub round fails on purpose", sample });
  expect(screen.getByText("Sample: this stub round fails on purpose")).toBeInTheDocument();
  expect(screen.getByText(sample)).toBeInTheDocument();
  expect(screen.queryByText(/a model call failed/)).not.toBeInTheDocument();
  cleanup();
  show(failedRound);
  expect(screen.getByText("This round couldn't finish")).toBeInTheDocument();
  expect(screen.getByText(/for example a model call failed/)).toBeInTheDocument();
});

test("no safe change offers Skip only", () => {
  const onAnswer = show(noSafe);
  expect(screen.getByText("No safe change found in this round")).toBeInTheDocument();
  expect(screen.getByText("the map stays as it was")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Stop fixing" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Skip this round" }));
  expect(onAnswer).toHaveBeenCalledWith(round1.skip);
});

test("an extra round with no card says the map stays and offers Continue", () => {
  const question = "No change fixed rule 8 and kept every must rule and a clearly fair play";
  const extra = { ...noSafe, round: 5, round_kind: "suggestions" as const, failing: [8], question };
  const onAnswer = show(extra);
  expect(screen.getByText("Extra round 1: Suggestions")).toBeInTheDocument();
  expect(screen.getByText(question)).toBeInTheDocument();
  expect(screen.getByText("The map stays as it is.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Skip this round/ })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /Continue/ }));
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

test("the numbers behind the short line sit behind a Details fold", () => {
  show({ ...round1, escalation: "Rules 3 and 12 still fail.", escalation_details: "Rule 3 still fails (3.8 s); rule 12 still fails (62%)." });
  const details = screen.getByText("Details").closest("details");
  expect(details).not.toBeNull();
  expect(details).not.toHaveAttribute("open");
  expect(screen.getByText(/62%/)).toBeInTheDocument();
});

const tried = [
  { idea: "Move the cover right of X left by 1.2 m", code: "keep_out", reason: "Refused: the changed cover right of X would sit 3.1 m from X, under the 4 m minimum." },
  { idea: "Add a low cover 2 x 2 m, 7 m from spawn B", code: "no_better", reason: "Tested with the bots: no better than now (no fewer failing rules, under 3 points fairer)." },
];

test("a round with no safe change says what the agent tried and why each was refused", () => {
  show({ ...noSafe, tried, tried_more: 2 });
  const fold = screen.getByText("What the agent tried").closest("details");
  expect(fold).not.toHaveAttribute("open");
  expect(fold).toHaveTextContent("would sit 3.1 m from X, under the 4 m minimum");
  expect(fold).toHaveTextContent("and 2 more ideas");
});

test("a question from before the ideas were kept shows no fold", () => {
  show(noSafe);
  expect(screen.queryByText("What the agent tried")).not.toBeInTheDocument();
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

test("keys are ignored while typing, while sending, and while the stop question is open", () => {
  const onAnswer = show(round1);
  const field = document.createElement("input");
  document.body.append(field);
  fireEvent.keyDown(field, { key: "s" });
  field.remove();
  expect(onAnswer).not.toHaveBeenCalled();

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

test("S walks back while the pointer is locked on the model", () => {
  show(round1);
  Object.defineProperty(document, "pointerLockElement", { configurable: true, value: document.body });
  try {
    press("s");
    expect(screen.getAllByTestId("fix-card")[0]).toHaveAttribute("data-selected", "false");
  } finally {
    Reflect.deleteProperty(document, "pointerLockElement");
  }
  press("s");
});

test("with onShowOnMap each card has a Show on map button that hands over its After; without it none", () => {
  const onShowOnMap = vi.fn();
  const { unmount } = render(
    <FixRoundCards question={round1} sending={false} failed={false} onAnswer={vi.fn()} onShowOnMap={onShowOnMap} />,
  );
  const buttons = screen.getAllByRole("button", { name: "Show on map" });
  expect(buttons).toHaveLength(round1.options.length);
  fireEvent.click(buttons[1]);
  const second = round1.options[1];
  expect(onShowOnMap).toHaveBeenCalledWith({ id: second.id, label: second.label, layout: second.after, before: second.before, actions: second.actions }, 2);
  unmount();
  show(round1);
  expect(screen.queryByRole("button", { name: "Show on map" })).not.toBeInTheDocument();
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

test("only fix-round and Openings questions go to the tray", () => {
  expect(hasCards(round1 as unknown as Question)).toBe(true);
  const bare = { ...round1, options: round1.options.map(({ id, label }) => ({ id, label })) };
  expect(hasCards(bare as unknown as Question)).toBe(false); // plain choices stay a dialog
  expect(hasCards({ interrupt_id: "q", round: 0, question: "?", options: [], skip: "skip" })).toBe(false);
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
  expect(screen.getByText("Fixes no must rule.")).toBeInTheDocument();
});

test("a card that fixes no rule says what it improves, from the server's text", () => {
  const improves =
    "Closer to fair (rule 12): over both arrangements A wins 67.2% → 62.5%, fair is 45-55%. Fixes suggestion 11 (Similar timing to X): timing gap 23.5% → 8.2%, limit 10%. Later rounds can do the rest.";
  show({ ...round1, options: [{ ...round1.options[0], fixes: [], reason: improves }] });
  const card = within(cards()[0]);
  expect(card.getByText("Fixes no must rule.")).toBeInTheDocument();
  expect(card.getByText(improves)).toBeInTheDocument();
  expect(card.queryByText(/only moves the bots' numbers/)).not.toBeInTheDocument();
});

// The change outline on the maps.
const kinds = (root: ParentNode, name: string) => root.querySelectorAll(`[data-kind="${name}"]`);

test("a moved spawn: before rings the old spot, after outlines it with an arrow and rings the new one", () => {
  const { before, after } = round1.options[1];
  const [fromX, fromY] = before.markers.spawn_a;
  const [toX] = after.markers.spawn_a;
  const { container } = render(
    <>
      <ChangeMap view="before" before={before} after={after} />
      <ChangeMap view="after" before={before} after={after} />
    </>,
  );
  const [now, later] = Array.from(container.querySelectorAll('[data-testid="change-outline"]'));
  const [nowMap, laterMap] = Array.from(container.querySelectorAll('[data-testid="map-2d"]'));
  expect(kinds(nowMap, "ghost-marker")).toHaveLength(0);
  expect(kinds(nowMap, "move-arrow")).toHaveLength(0);
  expect(kinds(now, "change-ring")[0]).toHaveAttribute("cx", String(fromX));
  expect(kinds(now, "change-ring")[0]).toHaveAttribute("cy", String(fromY));
  expect(kinds(laterMap, "ghost-marker")).toHaveLength(1);
  const old = kinds(laterMap, "ghost-marker")[0].querySelector("circle")!;
  expect(old).toHaveAttribute("cx", String(fromX));
  expect(old).toHaveClass("fill-none"); // an outline, not a second marker
  expect(kinds(laterMap, "ghost-marker")[0].querySelector("text")).toBeNull(); // no second letter
  expect(kinds(laterMap, "move-arrow")).toHaveLength(1);
  expect(kinds(later, "change-ring")[0]).toHaveAttribute("cx", String(toX));
});

test("a move shorter than the marker shows the outline alone, with no arrow", () => {
  const { before } = round1.options[0];
  const [x, y] = before.markers.spawn_b;
  const nudged = { ...before, markers: { ...before.markers, spawn_b: [x + 0.4, y] as [number, number] } };
  const { container } = render(<ChangeMap view="after" before={before} after={nudged} />);
  expect(kinds(container, "ghost-marker")).toHaveLength(1);
  expect(kinds(container, "move-arrow")).toHaveLength(0);
});

test("a walk label covers no marker, in Now and After", () => {
  const { before, after } = round1.options[0];
  for (const view of ["before", "after"] as const) {
    const lanes = cardLanes({ id: "move_spawn_b", fixes: [11] }, WALKS, null).filter((lane) => (lane.phase ?? "now") === (view === "after" ? "after" : "now"));
    const { container } = render(<ChangeMap view={view} before={before} after={after} lanes={lanes} />);
    const layout = view === "before" ? before : after;
    const r = Math.max(...layout.size_m) / 33;
    const labels = Array.from(kinds(container, "walk-label"));
    expect(labels).toHaveLength(2);
    for (const label of labels) {
      const [x, y] = [Number(label.getAttribute("x")), Number(label.getAttribute("y"))];
      const [halfW, halfH] = [label.textContent!.length * Math.max(...layout.size_m) * 0.01, Math.max(...layout.size_m) / 50];
      for (const [mx, my] of Object.values(layout.markers) as [number, number][]) {
        const gap = Math.hypot(mx - Math.min(Math.max(mx, x - halfW), x + halfW), my - Math.min(Math.max(my, y - halfH), y + halfH));
        expect(gap).toBeGreaterThan(r);
      }
    }
    cleanup();
  }
});

const WALKS: FixRoundQuestion["lanes"] = [
  { rule: 11, kind: "walk", points: [[13, 34.7], [20, 25], [32.3, 19.9]], options: ["move_spawn_b"], spawn: "A", length_m: 31.2, time_s: 6.2, phase: "now" },
  { rule: 11, kind: "walk", points: [[52.9, 10.5], [32.3, 19.9]], options: ["move_spawn_b"], spawn: "B", length_m: 40.6, time_s: 8.1, phase: "now" },
  { rule: 11, kind: "walk", points: [[13, 34.7], [20, 25], [32.3, 19.9]], options: ["move_spawn_b"], spawn: "A", length_m: 31.2, time_s: 6.2, phase: "after" },
  { rule: 11, kind: "walk", points: [[48, 14], [32.3, 19.9]], options: ["move_spawn_b"], spawn: "B", length_m: 32, time_s: 6.4, phase: "after" },
];

test("a card that evens out the walks leads with one plain line and draws the labelled walks in Now and After", () => {
  show({ ...round1, lanes: WALKS });
  const first = within(cards()[0]);
  expect(first.getByTestId("card-effect")).toHaveTextContent("B now reaches X about as fast as A: the walks were 1.9 s apart, now 0.2 s.");
  expect(cards()[0].firstElementChild!.nextElementSibling!.firstElementChild).toBe(first.getByTestId("card-effect")); // before the map
  fireEvent.click(first.getByRole("button", { name: "Now" }));
  expect(kinds(cards()[0], "walk-line")).toHaveLength(2);
  expect(Array.from(kinds(cards()[0], "walk-label")).map((n) => n.textContent)).toEqual(["A 31.2 m, 6.2 s", "B 40.6 m, 8.1 s"]);
  fireEvent.click(first.getByRole("button", { name: "After" }));
  expect(kinds(cards()[0], "walk-line")).toHaveLength(2);
  expect(Array.from(kinds(cards()[0], "walk-label")).map((n) => n.textContent)).toEqual(["A 31.2 m, 6.2 s", "B 32.0 m, 6.4 s"]);
  expect(first.getByText("The dotted lines are the walks to X after this fix.")).toBeInTheDocument();
  expect(first.queryByText(/this fix evens out/)).not.toBeInTheDocument();
  // The card with no walks of its own has no effect line.
  expect(within(cards()[1]).queryByTestId("card-effect")).not.toBeInTheDocument();
});

const PARTIAL_WALKS: FixRoundQuestion["lanes"] = [
  { rule: 11, kind: "walk", points: [[13, 34.7], [20, 25], [32.3, 19.9]], options: ["move_spawn_b"], spawn: "A", length_m: 29.5, time_s: 5.9, phase: "now", gap_pct: 22.4, limit_pct: 10 },
  { rule: 11, kind: "walk", points: [[52.9, 10.5], [32.3, 19.9]], options: ["move_spawn_b"], spawn: "B", length_m: 38, time_s: 7.6, phase: "now", gap_pct: 22.4, limit_pct: 10 },
  { rule: 11, kind: "walk", points: [[13, 34.7], [20, 25], [32.3, 19.9]], options: ["move_spawn_b"], spawn: "A", length_m: 29.5, time_s: 5.9, phase: "after", clears: false, gap_pct: 13.2, limit_pct: 10 },
  { rule: 11, kind: "walk", points: [[48, 14], [32.3, 19.9]], options: ["move_spawn_b"], spawn: "B", length_m: 34, time_s: 6.8, phase: "after", clears: false, gap_pct: 13.2, limit_pct: 10 },
];

test("a card that narrows the gap without clearing rule 11 still shows the walks in Now and After and says what changed", () => {
  show({ ...round1, lanes: PARTIAL_WALKS });
  const first = within(cards()[0]);
  expect(first.getByTestId("card-effect")).toHaveTextContent("B's walk is 0.8 s shorter; the walks now differ by 13.2% of the slower one (was 22.4%, limit 10.0%).");
  expect(kinds(cards()[0], "walk-line")).toHaveLength(2); // After is the default view
  expect(Array.from(kinds(cards()[0], "walk-label")).map((n) => n.textContent)).toEqual(["A 29.5 m, 5.9 s", "B 34.0 m, 6.8 s"]);
  fireEvent.click(first.getByRole("button", { name: "Now" }));
  expect(Array.from(kinds(cards()[0], "walk-label")).map((n) => n.textContent)).toEqual(["A 29.5 m, 5.9 s", "B 38.0 m, 7.6 s"]);
  expect(first.getByText("The dotted lines are the walks to X this fix changes.")).toBeInTheDocument();
  expect(first.queryByText(/this fix evens out/)).not.toBeInTheDocument();
});

test("the walks sit under the markers so no letter is crossed, and the old spot and its arrow over them", () => {
  const { before, after } = round1.options[0];
  const lanes = cardLanes({ id: "move_spawn_b", fixes: [11] }, WALKS, null);
  const { container } = render(<ChangeMap view="after" before={before} after={after} lanes={lanes} />);
  const children = Array.from(container.querySelector('[data-testid="map-2d"]')!.children);
  const at = (selector: string) => children.findIndex((el) => el.matches(selector));
  const markers = ["spawn_a", "spawn_b", "objective"].map((key) => at(`[data-kind="${key}"]`));
  expect(markers.every((i) => i >= 0)).toBe(true);
  expect(at('[data-testid="change-under"]')).toBeGreaterThanOrEqual(0);
  for (const i of markers) expect(i).toBeGreaterThan(at('[data-testid="change-under"]'));
  expect(at('[data-testid="change-outline"]')).toBeGreaterThan(Math.max(...markers)); // the old spot and its arrow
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
  const gone = later.querySelectorAll('[data-kind="removed-wall"]');
  expect(gone).toHaveLength(1);
  expect(gone[0]).toHaveClass("stroke-destructive");
  expect(gone[0]).toHaveAttribute("stroke-dasharray");
});

test("a removed cover is a red dashed outline in After, a moved one has none", () => {
  const { before, after } = round1.options[0];
  const without = { ...after, covers: after.covers.slice(1) };
  const removed = [{ action: "remove_cover", index: 0 }];
  const { container } = render(
    <>
      <ChangeMap view="after" before={before} after={without} actions={removed} />
      <ChangeMap view="after" before={before} after={without} actions={[{ action: "move_cover", index: 0, by: [1, 0] }]} />
    </>,
  );
  const [first, second] = Array.from(container.querySelectorAll('[data-testid="change-outline"]'));
  const gone = kinds(first, "removed-cover");
  expect(gone).toHaveLength(1);
  expect(gone[0]).toHaveClass("stroke-destructive", "fill-destructive/10");
  expect(gone[0]).toHaveAttribute("stroke-dasharray");
  expect(kinds(second, "removed-cover")).toHaveLength(0);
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
  fireEvent.focus(within(cards()[0]).getByText("Rule 3").closest("[data-rule]")!);
  await waitFor(() => expect(tip()).toHaveTextContent(/^Rule 3$/));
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
  const ghost = kinds(out, "removed-wall");
  expect(ghost).toHaveLength(1);
  const ys = ghost[0].getAttribute("points")!.split(" ").map((p) => Number(p.split(",")[1]));
  expect(Math.min(...ys)).toBeCloseTo(8);
  expect(Math.max(...ys)).toBeCloseTo(11);
});

// The Openings step after the rounds: one card per open gap, a low fence across it.
const before = round1.options[0].before;
const fencePoints: [[number, number], [number, number], [number, number], [number, number]] = [[12.29, 45.67], [9.89, 44.07], [10.11, 43.73], [12.51, 45.33]];
const openings: OpeningsQuestion = {
  interrupt_id: "o1",
  kind: "openings",
  round: 0,
  question: "Show the map's edge with a low fence?",
  skip: "skip",
  escalation: "",
  failing: [3],
  problem: null,
  stop: null,
  retry: null,
  options: [
    {
      ...round1.options[0],
      id: "fence_1",
      label: "Add a low fence across the 2.9 m opening at (11.2, 44.7), 20 m from spawn A",
      cost: 3,
      actions: [{ action: "add_fence", a: [12.4, 45.5], b: [10, 43.9] }],
      after: { ...before, covers: [...before.covers, { points: fencePoints, height: "low" }] },
      fixes: [],
      reason: "Shows the map's edge at this opening; players still see out over the low fence.",
    },
  ],
};

test("the Openings step shows a fence card with its map and numbers, and no Stop", () => {
  show(openings);
  expect(screen.getByRole("heading", { name: "Openings: close the map's edge with low fences?" })).toBeInTheDocument();
  expect(screen.getByText(/An opening stays open unless you approve its fence/)).toBeInTheDocument();
  const [card] = cards();
  expect(within(card).getByRole("heading", { name: `Option 1: ${openings.options[0].label}` })).toBeInTheDocument();
  expect(within(card).getAllByTestId("map-2d")).toHaveLength(1);
  expect(within(card).getByText(/Fixes no must rule/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Stop fixing" })).not.toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument(); // every gap has a card
});

test("approving the fence sends its id; keeping the openings open sends skip", () => {
  const onAnswer = show(openings);
  within(cards()[0]).getByRole("button", { name: /Approve/ }).click();
  fireEvent.click(screen.getByRole("button", { name: /Keep the openings open/ }));
  press("S");
  expect(onAnswer.mock.calls).toEqual([["fence_1"], ["skip"], ["skip"]]);
});

test("the card that fences every opening comes first, with every fence outlined after; key 4 picks the last of four", () => {
  const fence = (id: string, shift: number) => ({
    ...openings.options[0],
    id,
    after: { ...before, covers: [...before.covers, { points: fencePoints.map(([x, y]) => [x + shift, y]) as typeof fencePoints, height: "low" as const }] },
  });
  const singles = [fence("fence_1", 0), fence("fence_2", 20), fence("fence_3", 40)];
  const every = {
    ...openings.options[0],
    id: "fence_all",
    label: "Fence all openings",
    cost: 9,
    actions: singles.flatMap((s) => s.actions),
    after: { ...before, covers: [...before.covers, ...singles.map((s) => s.after.covers.at(-1)!)] },
  };
  const onAnswer = show({ ...openings, options: [every, ...singles] });
  const shown = cards();
  expect(shown).toHaveLength(4);
  expect(within(shown[0]).getByRole("heading", { name: "Option 1: Fence all openings" })).toBeInTheDocument();
  expect(within(shown[0]).getByText("one click")).toBeInTheDocument();
  expect(within(shown[0]).getByText("9")).toBeInTheDocument();
  expect(kinds(shown[0], "change-cover")).toHaveLength(3); // After shows every fence
  fireEvent.click(within(shown[0]).getByRole("button", { name: "Now" }));
  expect(kinds(shown[0], "change-cover")).toHaveLength(0);
  press("4");
  expect(shown[3]).toHaveAttribute("data-selected", "true");
  within(shown[0]).getByRole("button", { name: /Approve/ }).click();
  expect(onAnswer.mock.calls.at(-1)).toEqual(["fence_all"]);
});

test("a gap without a card is named in the Alert", () => {
  show({ ...openings, escalation: "No fence at the 3.2 m opening at (7, 31.8): too close to X." });
  expect(screen.getByRole("alert")).toHaveTextContent("No fence at the 3.2 m opening");
});

test("a capped option says its bot test ran on fewer rounds; the others say nothing", () => {
  show(round3);
  const notes = screen.queryAllByTestId("capped-note");
  expect(notes).toHaveLength(1);
  expect(notes[0]).toHaveTextContent("Tested on only 34 rounds per side: the rounds ran long, so the bot test stopped early.");
  expect(within(cards()[1]).getByTestId("capped-note")).toBeInTheDocument();
});

test("an older capped option without the rounds played still says it was a short test", () => {
  const options = round3.options.map((o, i) => (i === 1 ? { ...o, rounds_played: undefined } : o));
  show({ ...round3, options });
  expect(screen.getByTestId("capped-note")).toHaveTextContent("Tested on fewer rounds: the rounds ran long, so the bot test stopped early.");
});

const side = (rate: number, ci: [number, number], borderline: boolean) => ({ a_win_rate: rate, a_win_ci95: ci, borderline });
const borderlineCard = {
  ...round1,
  options: [
    {
      ...round1.options[1],
      normal: side(0.52, [0.505, 0.535], false),
      swapped: side(0.462, [0.447, 0.478], true),
      borderline: true,
    },
    { ...round1.options[0], borderline: false },
  ],
} as FixRoundQuestion;

test("a borderline card: the bar says Borderline and the rule 12 chip is marked with its hover", async () => {
  show(borderlineCard);
  const bars = Array.from(cards()[0].querySelectorAll("[data-fairness]"));
  expect(bars.map((bar) => bar.getAttribute("data-fairness"))).toEqual(["Fair", "Borderline"]);
  const chip = cards()[0].querySelector('[data-rule="12"]') as HTMLElement;
  expect(chip).toHaveTextContent("12 Bots say fair · borderline");
  fireEvent.focus(chip);
  await waitFor(() =>
    expect(tip()).toHaveTextContent("Fair on this test, but sides swapped could be 44.7%: another playtest may say unfair"),
  );
});

test("a card borderline by its likely range: now → after adds · borderline, the hover gives the range", async () => {
  const near = { ...round1.options[1], normal: side(0.53, [0.515, 0.545], false), swapped: side(0.5, [0.485, 0.515], false), spawn_a_win_rate: 0.54, spawn_a_likely: [0.525, 0.555], borderline: true, fixes: [12] };
  show({ ...round1, today: { ...today, spawn_a_win_rate: 0.671 }, options: [near, round1.options[0]] } as FixRoundQuestion);
  expect(within(cards()[0]).getByTestId("over-both")).toHaveTextContent("Over both arrangements A wins 67.1% → after the change A wins 54.0% · borderline");
  expect(cards()[0].querySelector('[data-rule="12"]')).toHaveTextContent("12 Bots say fair · borderline");
  fireEvent.focus(within(cards()[0]).getByTestId("over-both-borderline"));
  await waitFor(() => expect(tip()).toHaveTextContent("Near the fair line: another bot test could read 52.5–55.5%, so a small change may make it unfair"));
  expect(within(cards()[1]).queryByTestId("over-both-borderline")).not.toBeInTheDocument();
});

test("a card that is not borderline has no mark", () => {
  show(round1);
  expect(cards()[1].querySelector('[data-rule="12"]')).not.toHaveTextContent("borderline");
  expect(cards()[1]).not.toHaveTextContent("Borderline");
});

test("a card lists the rules it breaks, a suggestion marked as one", async () => {
  const [first] = round1.options;
  const rule11 = { id: 11, name: "Similar timing to X", kind: "suggest", explanation: "A and B reach X at different times.", location: [] };
  fetchMock.mockImplementationOnce(async () => new Response(JSON.stringify({ ...check, rules: [...rules, rule11] }), { status: 200 }));
  show({ ...round1, options: [{ ...first, fixes: [12], breaks: [11], reason: "Fixes rule 12 (Bots say fair). Breaks rule 11 (Similar timing to X, suggestion)." }] }, { runId: "r1" });
  const broken = within(screen.getByRole("list", { name: "Rules this option breaks" }));
  await waitFor(() => expect(broken.getByText(/Similar timing to X/)).toBeInTheDocument());
  expect(broken.getByText(/suggestion/)).toBeInTheDocument();
  expect(screen.getByText(/Breaks rule 11 \(Similar timing to X, suggestion\)\./)).toBeInTheDocument();
});

test("a card that breaks nothing has no breaks row", () => {
  show(round1);
  expect(screen.queryByRole("list", { name: "Rules this option breaks" })).not.toBeInTheDocument();
});

test("a card that fixes no rule but breaks one does not say it only moves the numbers", () => {
  const [first] = round1.options;
  show({ ...round1, options: [{ ...first, fixes: [], breaks: [11], reason: "Breaks rule 11 (Similar timing to X, suggestion)." }] });
  expect(screen.getByText("Fixes no must rule.")).toBeInTheDocument();
  expect(screen.queryByText(/only moves the bots/)).not.toBeInTheDocument();
  expect(screen.getByRole("list", { name: "Rules this option breaks" })).toBeInTheDocument();
});

test("on a short window a lone card puts the map beside the text; several cards stay in a column", () => {
  const content = (i: number) => cards()[i].querySelector('[data-slot="card-content"]')!;
  const { unmount } = render(
    <FixRoundCards question={{ ...round1, options: [round1.options[0]] }} sending={false} failed={false} onAnswer={vi.fn()} />,
  );
  expect(content(0)).toHaveClass("md:short:grid", "md:short:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]");
  expect(cards()[0].closest(".items-stretch")!).toHaveClass("md:short:grid-cols-[minmax(0,60rem)]");
  expect(cards()[0].querySelector("svg")).toHaveClass("short:max-h-[calc(50dvh-4rem)]", "short:w-auto", "short:max-w-full");
  unmount();
  show(round1);
  expect(cards()[0].closest(".items-stretch")!).not.toHaveClass("md:short:grid-cols-[minmax(0,60rem)]");
  expect(content(0)).not.toHaveClass("md:short:grid");
  expect(content(1)).not.toHaveClass("md:short:grid");
});
