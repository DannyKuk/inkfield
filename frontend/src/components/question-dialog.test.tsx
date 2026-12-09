import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Question } from "@/lib/api";
import fixture from "@/lib/fix-round.fixture.json";
import { QuestionDialog } from "./question-dialog";

const letters: Question = {
  interrupt_id: "q-letters",
  round: 0,
  question: "Which mark is which?",
  skip: "skip",
  options: [
    { id: "c0", label: "Mark 1", image: "data:image/png;base64,AAAA", read: "A" },
    { id: "c1", label: "Mark 2", image: "data:image/png;base64,BBBB", read: "A" },
    { id: "c2", label: "Mark 3", image: "data:image/png;base64,CCCC", read: "X" },
  ],
};

// A fourth mark that is read as B: A is doubled, nothing is missing.
const letters4: Question = {
  ...letters,
  options: [...letters.options, { id: "c3", label: "Mark 4", image: "data:image/png;base64,DDDD", read: "B" }],
};

const area: Question = {
  interrupt_id: "q-area",
  round: 0,
  question: "Is this a room or a solid block?",
  skip: "skip",
  options: [
    { id: "room", label: "Room with a missing door" },
    { id: "block", label: "Solid block" },
  ],
  // Extra fields the reader may send.
  ...({ area: { polygon: [[0, 0], [10, 0], [10, 6], [0, 6]], area_m2: 60 }, suggestion: "room" } as object),
};

// The paper sample's ground behind its bottom-left gap, trimmed.
const outsideArea = {
  polygon: [[5.25, 33.75], [12.25, 46.75], [45.75, 46.75], [5.25, 46.75]],
  area_m2: 147,
  gaps: [[[12.45, 45.47], [10.05, 43.87]]],
  point: [9.75, 46.75],
  walls: [[[10.05, 43.87], [5.3, 10.0]], [[12.45, 45.47], [45.7, 46.3]]],
};
const outside: Question = {
  interrupt_id: "q-outside",
  round: 0,
  question: "Is the tinted ground outside the map? Players can walk through the dashed gap to 147 m² of ground.",
  skip: "skip",
  ...({ kind: "outside" } as object),
  options: [
    { id: "outside", label: "Outside the map", area: outsideArea },
    { id: "map", label: "Part of the map", area: outsideArea },
  ],
};

const fixes: Question = {
  interrupt_id: "q-fix",
  round: 1,
  question: "Which fix do you approve?",
  skip: "skip",
  options: [
    { id: "move_spawn_b", label: "Move spawn B 4 m up", cost: 1 },
    { id: "move_x", label: "Move X 3 m right", cost: 2 },
  ],
};

function show(question: Question, props: Partial<Parameters<typeof QuestionDialog>[0]> = {}) {
  const onAnswer = vi.fn();
  render(
    <QuestionDialog
      question={question}
      open
      onOpenChange={() => {}}
      sending={false}
      failed={false}
      onAnswer={onAnswer}
      {...props}
    />,
  );
  return onAnswer;
}

const send = () => screen.getByRole("button", { name: "Send answer" });
const radio = (name: string | RegExp) => screen.getByRole("radio", { name });

// The A / B / X / Other group of one mark.
const group = (n: number) => screen.getByRole("group", { name: `Mark ${n}` });
const choose = (n: number, letter: string) =>
  fireEvent.click(Array.from(group(n).querySelectorAll("button")).find((b) => b.textContent === letter)!);

test("every dialog opens with a small eyebrow line and a rule under the header", () => {
  show(letters);
  const header = document.querySelector('[data-slot="dialog-header"]')!;
  expect(header).toHaveClass("border-b");
  expect(header.querySelector(".eyebrow")).toHaveTextContent("Read · the run waits for you");
});

test("letters: shows every cutout with what we read and stays disabled until one A, B and X", () => {
  show(letters);
  expect(screen.getAllByRole("img")).toHaveLength(3);
  expect(screen.getAllByText(/we read:/)).toHaveLength(3);
  expect(screen.getByText("Still missing: B")).toBeInTheDocument();
  expect(send()).toBeDisabled();
  choose(2, "B");
  expect(screen.getByText("Ready to send")).toBeInTheDocument();
  expect(send()).toBeEnabled();
  expect(screen.getByText("you changed it")).toBeInTheDocument();
});

test("letters: shows the wider picture of each mark when the server sent one, else the cutout", () => {
  const wide = {
    ...letters,
    options: [{ ...letters.options[0], context_image: "data:image/jpeg;base64,WIDE" }, ...letters.options.slice(1)],
  } as Question;
  show(wide);
  const pictures = screen.getAllByRole("img");
  expect(pictures[0]).toHaveAttribute("src", "data:image/jpeg;base64,WIDE");
  expect(pictures[1]).toHaveAttribute("src", "data:image/png;base64,BBBB");
});

test("the Just the letter example keeps the letter's stroke inside the dashed box", () => {
  show(letterWall);
  const drawing = screen.getByRole("img", { name: "A line that is part of the letter" });
  const box = drawing.querySelector("rect")!;
  const left = Number(box.getAttribute("x"));
  const right = left + Number(box.getAttribute("width"));
  const stroke = drawing.querySelector("line")!;
  for (const x of [stroke.getAttribute("x1"), stroke.getAttribute("x2")]) {
    expect(Number(x)).toBeGreaterThan(left);
    expect(Number(x)).toBeLessThan(right);
  }
});

test("letters: two of the same letter blocks sending", () => {
  show(letters4);
  expect(screen.getByText("More than one: A")).toBeInTheDocument();
  expect(send()).toBeDisabled();
});

test("letters: sends the pick of every cutout", () => {
  const onAnswer = show(letters);
  choose(2, "B");
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledWith(JSON.stringify({ c0: "A", c1: "B", c2: "X" }));
});

test("letters: Other is a choice, so a spare mark can be set aside", () => {
  const onAnswer = show(letters4);
  choose(2, "Other");
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledWith(JSON.stringify({ c0: "A", c1: "other", c2: "X", c3: "B" }));
});

const letterWall: Question = {
  interrupt_id: "q-letter-wall",
  round: 0,
  question: "Does a wall touch any of these letters?",
  skip: "skip",
  ...({ kind: "letter_wall" } as object),
  options: [
    { id: "c3", label: "A", image: "data:image/png;base64,AAAA", context_image: "data:image/jpeg;base64,WIDE", read: "A", skip_keeps: false },
    { id: "c0", label: "B", image: "data:image/png;base64,BBBB", read: "B", skip_keeps: true },
    { id: "c5", label: "X", image: "data:image/png;base64,CCCC", read: "X", skip_keeps: false },
  ],
};

const pickFor = (letter: string, label: string) =>
  fireEvent.click(
    Array.from(screen.getByRole("group", { name: `Letter ${letter}` }).querySelectorAll("button")).find(
      (b) => b.textContent === label,
    )!,
  );

test("letter wall: two examples first, then each letter's wider picture; the picks start as skip would leave them", () => {
  const onAnswer = show(letterWall);
  expect(screen.getByRole("heading", { name: "Does a wall touch any of these letters?" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "A line that is part of the letter" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "A wall under the letter" })).toBeInTheDocument();
  const crops = screen.getAllByRole("img", { name: /and the sketch round it/ });
  expect(crops).toHaveLength(3);
  expect(crops[0]).toHaveAttribute("src", "data:image/jpeg;base64,WIDE"); // the wide picture, not the tight cutout
  expect(crops[1]).toHaveAttribute("src", "data:image/png;base64,BBBB"); // an older server sends only the cutout
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledWith(JSON.stringify({ c3: "letter", c0: "keep", c5: "letter" }));
});

test("letter wall: says it in plain words, with what the map gets for each pick", () => {
  show(letterWall);
  expect(screen.queryByText(/leaves every line/)).not.toBeInTheDocument();
  expect(screen.getAllByText("Just the letter").length).toBeGreaterThan(1); // an example and a button each
  expect(screen.getAllByRole("img", { name: "The map gets the marker alone" })).toHaveLength(2);
  expect(screen.getAllByRole("img", { name: "The map gets a wall with the marker on it" })).toHaveLength(1);
  pickFor("A", "Keep the wall");
  expect(screen.getAllByRole("img", { name: "The map gets a wall with the marker on it" })).toHaveLength(2);
});

test("letter wall: the preview shows the map's own marker for each letter", () => {
  show(letterWall);
  const kinds = Array.from(document.querySelectorAll("[data-kind]")).map((g) => g.getAttribute("data-kind"));
  expect(kinds).toEqual(["spawn_a", "spawn_b", "objective"]);
});

test("letter wall: keep the wall under the A and just the letter for the B", () => {
  const onAnswer = show(letterWall);
  pickFor("A", "Keep the wall");
  pickFor("B", "Just the letter");
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledWith(JSON.stringify({ c3: "keep", c0: "letter", c5: "letter" }));
  fireEvent.click(screen.getByRole("button", { name: "Skip" }));
  expect(onAnswer).toHaveBeenLastCalledWith("skip");
});

test("area: draws what each option does, sends nothing on a pick, and sends the pick on Send", () => {
  const onAnswer = show(area);
  expect(screen.getByRole("heading", { name: "Is this a room or a solid block?" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Solid block: the area" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Room with a missing door: the area" })).toBeInTheDocument();
  expect(screen.getAllByText("About 60 m²")).toHaveLength(2);
  expect(screen.getByText("room")).toBeInTheDocument(); // the lean, only a hint
  expect(send()).toBeDisabled();
  expect(screen.getByText("Pick one, then send.")).toBeInTheDocument();
  fireEvent.click(radio(/^Solid block/));
  expect(onAnswer).not.toHaveBeenCalled();
  expect(radio(/^Solid block/)).toHaveAttribute("aria-checked", "true");
  fireEvent.click(radio(/^Room with a missing door/));
  expect(radio(/^Solid block/)).toHaveAttribute("aria-checked", "false");
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledTimes(1);
  expect(onAnswer).toHaveBeenCalledWith("room");
});

test("area: a picture from the server is shown above the options", () => {
  show({ ...area, ...({ image: "data:image/png;base64,AAAA" } as object) } as Question);
  expect(screen.getByRole("img", { name: "The area, cut from your sketch" })).toBeInTheDocument();
});

const writing = {
  interrupt_id: "q-writing",
  round: 0,
  question: "Is this writing a note, or part of the map?",
  skip: "skip",
  kind: "writing",
  image: "data:image/jpeg;base64,LINE",
  options: [
    { id: "note", label: "A note: leave it off the map" },
    { id: "map", label: "Part of the map: read it" },
  ],
} as Question;

test("writing: the boxed words, a card per answer with what it does, and leave it as drawn", () => {
  const onAnswer = show(writing);
  expect(screen.getByText("Read · the run waits for you")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Is this writing a note, or part of the map?" })).toBeInTheDocument();
  expect(screen.getByText(/We found a line of words inside the drawing \(boxed\)/)).toBeInTheDocument();
  expect(
    screen.getByText(/Everything in a thin blue box is left off the map if you pick note\.$/),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("img", {
      name: "The line of words, boxed on your sketch, with what a note leaves out in thin blue boxes",
    }),
  ).toHaveAttribute(
    "src",
    "data:image/jpeg;base64,LINE",
  );
  expect(screen.getByRole("img", { name: "The words greyed, left off the map" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "The words read as strokes" })).toBeInTheDocument();
  expect(screen.getByText("Left off the map, never read as walls or letters.")).toBeInTheDocument();
  expect(send()).toBeDisabled();
  fireEvent.click(radio(/^A note: leave it off the map/));
  expect(onAnswer).not.toHaveBeenCalled();
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledWith("note");
  fireEvent.click(screen.getByRole("button", { name: "Leave it as drawn" }));
  expect(onAnswer).toHaveBeenLastCalledWith("skip");
});

test("any other question gets a card per option and a skip; Send sends the pick", () => {
  const onAnswer = show(fixes);
  fireEvent.click(radio("Move X 3 m right"));
  expect(onAnswer).not.toHaveBeenCalled();
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledWith("move_x");
  fireEvent.click(screen.getByRole("button", { name: "Skip" }));
  expect(onAnswer).toHaveBeenLastCalledWith("skip");
});

test("while sending the choices and Send are disabled", () => {
  show(area, { sending: true });
  expect(radio(/^Solid block/)).toBeDisabled();
  expect(radio(/^Room with a missing door/)).toBeDisabled();
  expect(send()).toBeDisabled();
});

test("a failed send keeps the dialog open with an error and the choices", () => {
  show(letters, { failed: true });
  expect(screen.getByRole("alert")).toHaveTextContent("Couldn't send your answer. Try again.");
  expect(screen.getByText("Still missing: B")).toBeInTheDocument();
});

test("pressing Escape or the close button asks to hide the dialog; a click outside does not", () => {
  const onOpenChange = vi.fn();
  show(area, { onOpenChange });
  fireEvent.pointerDown(document.body);
  fireEvent.click(document.body);
  expect(onOpenChange).not.toHaveBeenCalled();
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(onOpenChange).toHaveBeenCalledWith(false, expect.anything());
  onOpenChange.mockClear();
  fireEvent.click(screen.getByRole("button", { name: "Close" }));
  expect(onOpenChange).toHaveBeenCalledWith(false, expect.anything());
});

test("letters: with fewer than three marks A, B and X can't all be set, only the stop is left", () => {
  const two = { ...letters, options: letters.options.slice(0, 2) } as Question;
  const onAnswer = show(two);
  expect(send()).toBeDisabled();
  expect(screen.getByRole("status")).toHaveTextContent("Fewer than three marks were found");
  fireEvent.click(screen.getByRole("button", { name: "None of these are right" }));
  expect(onAnswer).toHaveBeenCalledWith("skip");
});

test("letters: the stop says the run ends, and is hidden when the server offers no skip", () => {
  const { unmount } = render(
    <QuestionDialog question={letters} open onOpenChange={() => {}} sending={false} failed={false} onAnswer={() => {}} />,
  );
  expect(screen.getByText(/the run stops/)).toBeInTheDocument();
  unmount();
  show({ ...letters, skip: "" });
  expect(screen.queryByRole("button", { name: "None of these are right" })).not.toBeInTheDocument();
});

test("letters: a mark the map would lose says so, and a missing picture does not break the row", () => {
  const lost = {
    ...letters,
    kind: "letters",
    options: [{ ...letters.options[0], image: "", lost: true }, ...letters.options.slice(1)],
  } as Question;
  show(lost);
  expect(screen.getByText("Other leaves this small drawing out of the map.")).toBeInTheDocument();
  expect(screen.getByText("No picture")).toBeInTheDocument();
});

test("area: the outline comes from the options, and Leave it as drawn sends skip", () => {
  const fromOptions = {
    interrupt_id: "q",
    round: 0,
    question: "Is this a room or a solid block?",
    skip: "skip",
    kind: "block_or_room",
    options: ["room", "block"].map((id) => ({
      id,
      label: id,
      area: { polygon: [[0, 0], [4, 0], [4, 3]], area_m2: 6 },
      suggestion: "block",
    })),
  } as Question;
  const onAnswer = show(fromOptions);
  expect(screen.getAllByRole("img", { name: /: the area$/ })).toHaveLength(2);
  expect(screen.getByText("solid block")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Leave it as drawn" }));
  expect(onAnswer).toHaveBeenCalledWith("skip");
});

test("outside: one picture per answer; the pick only counts on Send, like the letter questions", () => {
  const onAnswer = show(outside);
  expect(screen.getByRole("heading", { name: "Is the tinted ground outside the map?" })).toBeInTheDocument();
  expect(screen.getByText(/^Players can walk through the dashed gap to 147 m² of ground\./)).toBeInTheDocument();
  expect(screen.queryByText(/Markers/)).not.toBeInTheDocument();
  const dropped = screen.getByRole("img", { name: "Outside the map: the ground behind the gap" });
  const kept = screen.getByRole("img", { name: "Part of the map: the ground behind the gap" });
  expect(dropped.querySelectorAll("[data-testid=gap]")).toHaveLength(0); // dropped: the gap becomes the edge
  expect(kept.querySelectorAll("[data-testid=gap]")).toHaveLength(1);
  expect(kept.querySelectorAll("[data-testid=wall]")).toHaveLength(2);
  expect(screen.getAllByText("About 147 m²")).toHaveLength(2);
  expect(send()).toBeDisabled();
  fireEvent.click(radio(/^Outside the map/));
  expect(onAnswer).not.toHaveBeenCalled(); // one click used to send
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledWith("outside");
  fireEvent.click(radio(/^Part of the map/));
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenLastCalledWith("map");
  fireEvent.click(screen.getByRole("button", { name: "Skip" }));
  expect(onAnswer).toHaveBeenLastCalledWith("skip");
});

test("outside clash: the server's note, the ground called outside outlined, one card per change", () => {
  const other = [[20, 34], [30, 34], [30, 40]];
  const clash = {
    ...outside,
    interrupt_id: "q-clash",
    question: "Your answers clash: is the tinted ground outside the map after all?",
    ...({ kind: "outside_clash", note: "You said it is part of the map, but players can reach it only through the 51 m² of ground you called outside (outlined). Skip leaves it off the map." } as object),
    options: [
      { id: "outside", label: "Outside the map", area: { ...outsideArea, others: [{ polygon: other, area_m2: 51.25 }, { polygon: other, area_m2: 48.25, label: "48.3 m²" }] } },
      { id: "map:1", label: "Keep the 51 m² on the map" },
    ],
  } as Question;
  const onAnswer = show(clash);
  expect(screen.getByText(/^You said it is part of the map/)).toBeInTheDocument();
  expect(screen.queryByText(/Nothing you drew changes/)).not.toBeInTheDocument();
  const picture = screen.getByRole("img", { name: "The ground behind the gap" });
  expect(picture.querySelectorAll("[data-testid=other-area]")).toHaveLength(2);
  expect(picture).toHaveTextContent("51 m²"); // whitespace normalised: the label has a no-break space
  expect(picture).toHaveTextContent("48.3 m²"); // the server's label, as on its button
  fireEvent.click(radio("Keep the 51 m² on the map"));
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledWith("map:1");
});

test("outside: without a text the dialog still asks", () => {
  show({ ...outside, question: "" });
  expect(screen.getByRole("heading", { name: "Is the tinted ground outside the map?" })).toBeInTheDocument();
});

test("outside: no skip id, no Skip; while sending the choices are disabled", () => {
  const { unmount } = render(
    <QuestionDialog question={{ ...outside, skip: "" }} open onOpenChange={() => {}} sending={false} failed={false} onAnswer={() => {}} />,
  );
  expect(screen.queryByRole("button", { name: "Skip" })).not.toBeInTheDocument();
  unmount();
  show(outside, { sending: true });
  expect(radio(/^Outside the map/)).toBeDisabled();
  expect(radio(/^Part of the map/)).toBeDisabled();
});

test("no skip id means no Skip button on any form", () => {
  const { unmount } = render(
    <QuestionDialog question={{ ...fixes, skip: "" }} open onOpenChange={() => {}} sending={false} failed={false} onAnswer={() => {}} />,
  );
  expect(screen.queryByRole("button", { name: "Skip" })).not.toBeInTheDocument();
  unmount();
  show({ ...area, skip: "" });
  expect(screen.queryByRole("button", { name: "Leave it as drawn" })).not.toBeInTheDocument();
});

test("a fix round is a wide dialog with the cards, and Hide to see the map closes it without answering", () => {
  const onOpenChange = vi.fn();
  const onAnswer = show(fixture.round1 as unknown as Question, { onOpenChange });
  expect(screen.getByRole("heading", { name: "Fix round 1 of 4: Spawns" })).toBeInTheDocument();
  expect(screen.getAllByTestId("fix-card")).toHaveLength(2);
  expect(screen.getByRole("dialog")).toHaveClass("sm:max-w-[min(70rem,calc(100%-2rem))]", "top-22");
  expect(screen.getByRole("dialog").className).not.toMatch(/(^|\s)(sm|xl):max-w-(xl|2xl)(\s|$)/);
  fireEvent.click(screen.getByRole("button", { name: "Hide to see the map" }));
  expect(onOpenChange).toHaveBeenCalledWith(false);
  expect(onAnswer).not.toHaveBeenCalled();
  fireEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
  expect(onAnswer).toHaveBeenCalledWith("move_spawn_b");
});

test("a fix round without maps and numbers still works as plain choices in the dialog", () => {
  const bare = { ...(fixture.round1 as unknown as Question) };
  const plain = { ...bare, options: (bare.options ?? []).map(({ id, label }) => ({ id, label })) } as Question;
  const onAnswer = show(plain);
  expect(screen.queryByTestId("fix-card")).not.toBeInTheDocument();
  fireEvent.click(radio("Move spawn B 4 m up"));
  fireEvent.click(send());
  expect(onAnswer).toHaveBeenCalledWith("move_spawn_b");
  expect(within(screen.getByRole("dialog")).queryByRole("heading", { name: /Fix round/ })).not.toBeInTheDocument();
});

// The reading's walls, so each mark can be shown where it sits.
const onMap = {
  ...letters,
  kind: "letters",
  size_m: [80, 60],
  walls: [[[0, 0], [80, 0]], [[80, 0], [80, 60]], [[0, 0], [0, 60]]],
  options: letters.options.map((o, i) => ({ ...o, position: [10 + i * 20, 12], radius: 1.5 })),
} as Question;

test("letters: every mark gets an on the map picture with the walls and a ring where it sits", () => {
  show(onMap);
  const pictures = screen.getAllByTestId("mark-on-map");
  expect(pictures).toHaveLength(3);
  expect(within(pictures[1]).getByRole("img", { name: "Where mark 2 is on the map" })).toBeInTheDocument();
  expect(within(pictures[1]).getByText("on the map")).toBeInTheDocument();
  expect(pictures[1].querySelectorAll('[data-kind="wall"]')).toHaveLength(3);
  const ring = pictures[1].querySelector("circle")!;
  expect([ring.getAttribute("cx"), ring.getAttribute("cy")]).toEqual(["30", "12"]);
  expect(pictures[1].querySelector("svg")).toHaveAttribute("viewBox", "0 0 80 60");
});

test("letters: a question with no walls or a mark with no position still lists the marks", () => {
  show(letters);
  expect(screen.queryByTestId("mark-on-map")).toBeNull();
  const noPosition = {
    ...onMap,
    options: [{ ...onMap.options[0], position: undefined }, ...onMap.options.slice(1)],
  } as Question;
  show(noPosition);
  expect(screen.getAllByTestId("mark-on-map")).toHaveLength(2);
});

test("a plain question widens from 1280 px, a fix round keeps its 70 rem width", () => {
  show(area);
  expect(screen.getByRole("dialog")).toHaveClass("sm:max-w-xl", "xl:max-w-2xl");
});

const suggestions: Question = {
  interrupt_id: "q-suggestions",
  round: 5,
  question: "Try another fix round?",
  skip: "skip",
  options: [{ id: "try", label: "Try another round" }],
  ...({
    kind: "suggestions",
    body: "All must rules are fixed and the bots say fair, but some suggested rules are still open:",
    open: [
      {
        rule: 8,
        name: "No extreme sightlines",
        checks: [
          "The walk from spawn A to X has a clear line of sight 47.6 m long; keep it under 40 m.",
          "Both teams' ways to X see each other across X from 22 m or more (A for 14 m of its walk, B for 10 m, longest line 36.6 m).",
        ],
        aimed: true,
      },
      { rule: 11, name: "Similar timing to X", checks: ["Spawn B reaches X 11% sooner."], aimed: false },
    ],
    hint: "Another round takes about 100 s and usually costs under $0.01 (at most $0.02).",
    extra: 1,
    extras: 2,
    failing: [],
    problem: null,
    stop: null,
    retry: null,
  } as object),
};

test("the extra-round question lists the open suggestions and answers try or skip", () => {
  const onAnswer = show(suggestions);
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByRole("heading", { name: "Try another fix round?" })).toBeInTheDocument();
  const open = within(dialog).getByRole("list", { name: "Suggested rules still open" });
  const items = [...open.querySelectorAll(":scope > li")];
  expect(items).toHaveLength(2); // rule 8 once, although two of its checks fail
  expect(items[0]).toHaveTextContent("8 No extreme sightlines");
  expect(within(items[0] as HTMLElement).getAllByRole("listitem")).toHaveLength(2);
  expect(items[0]).toHaveTextContent("The walk from spawn A to X has a clear line of sight 47.6 m long");
  expect(items[0]).toHaveTextContent("Both teams' ways to X see each other");
  expect(items[0]).not.toHaveTextContent("doesn't aim at it");
  expect(items[1]).toHaveTextContent("(this round doesn't aim at it)");
  expect(dialog).toHaveTextContent("about 100 s");
  fireEvent.click(within(dialog).getByRole("button", { name: "Try another round" }));
  expect(onAnswer).toHaveBeenLastCalledWith("try");
  fireEvent.click(within(dialog).getByRole("button", { name: "No, build the scene" }));
  expect(onAnswer).toHaveBeenLastCalledWith("skip");
});

test("a question saved with one entry per check still lists each rule once", () => {
  const old = {
    ...suggestions,
    open: [
      { rule: 8, name: "No extreme sightlines", text: "A long line.", aimed: true },
      { rule: 8, name: "No extreme sightlines", text: "A far duel.", aimed: true },
    ],
  } as unknown as Question;
  show(old);
  const open = within(screen.getByRole("dialog")).getByRole("list", { name: "Suggested rules still open" });
  expect(open.querySelectorAll(":scope > li")).toHaveLength(1);
  expect(open).toHaveTextContent("A long line.");
  expect(open).toHaveTextContent("A far duel.");
});

test("the extra-round question's buttons wait while the answer is sent", () => {
  show(suggestions, { sending: true });
  expect(screen.getByRole("button", { name: "No, build the scene" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Try another round" })).toBeDisabled();
});
