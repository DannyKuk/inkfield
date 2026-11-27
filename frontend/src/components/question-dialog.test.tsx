import { fireEvent, render, screen } from "@testing-library/react";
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
  question: "Is the tinted ground outside the map? Markers can walk through the dashed gap to 147 m² of ground.",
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

// The A / B / X / Other group of one mark.
const group = (n: number) => screen.getByRole("group", { name: `Mark ${n}` });
const choose = (n: number, letter: string) =>
  fireEvent.click(Array.from(group(n).querySelectorAll("button")).find((b) => b.textContent === letter)!);

test("letters: shows every cutout with what we read and stays disabled until one A, B and X", () => {
  show(letters);
  expect(screen.getAllByRole("img")).toHaveLength(3);
  expect(screen.getAllByText("we read: A")).toHaveLength(2);
  expect(screen.getByText("Still missing: B")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Send answer" })).toBeDisabled();
  choose(2, "B");
  expect(screen.getByText("Ready to send")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Send answer" })).toBeEnabled();
});

test("letters: two of the same letter blocks sending", () => {
  show(letters4);
  expect(screen.getByText("More than one: A")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Send answer" })).toBeDisabled();
});

test("letters: sends the pick of every cutout", () => {
  const onAnswer = show(letters);
  choose(2, "B");
  fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
  expect(onAnswer).toHaveBeenCalledWith(JSON.stringify({ c0: "A", c1: "B", c2: "X" }));
});

test("letters: Other is a choice, so a spare mark can be set aside", () => {
  const onAnswer = show(letters4);
  choose(2, "Other");
  fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
  expect(onAnswer).toHaveBeenCalledWith(JSON.stringify({ c0: "A", c1: "other", c2: "X", c3: "B" }));
});

const letterWall: Question = {
  interrupt_id: "q-letter-wall",
  round: 0,
  question: "Was a wall drawn under any of these letters?",
  skip: "skip",
  ...({ kind: "letter_wall" } as object),
  options: [
    { id: "c3", label: "A", image: "data:image/png;base64,AAAA", read: "A", skip_keeps: false },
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

test("letter wall: shows each letter's picture; the picks start as skip would leave them", () => {
  const onAnswer = show(letterWall);
  expect(screen.getByRole("heading", { name: "Was a wall drawn under any of these letters?" })).toBeInTheDocument();
  expect(screen.getAllByRole("img")).toHaveLength(3);
  fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
  expect(onAnswer).toHaveBeenCalledWith(JSON.stringify({ c3: "letter", c0: "keep", c5: "letter" }));
});

test("letter wall: keep the wall under the A and just the letter for the B", () => {
  const onAnswer = show(letterWall);
  pickFor("A", "Keep the wall");
  pickFor("B", "Just the letter");
  fireEvent.click(screen.getByRole("button", { name: "Send answer" }));
  expect(onAnswer).toHaveBeenCalledWith(JSON.stringify({ c3: "keep", c0: "letter", c5: "letter" }));
  fireEvent.click(screen.getByRole("button", { name: "Skip" }));
  expect(onAnswer).toHaveBeenLastCalledWith("skip");
});

test("area: draws the outline, shows the lean and sends the chosen button's id", () => {
  const onAnswer = show(area);
  expect(screen.getByRole("heading", { name: "Is this a room or a solid block?" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Outline of the area" })).toBeInTheDocument();
  expect(screen.getByText("About 60 m²")).toBeInTheDocument();
  expect(screen.getByText("room")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Solid block" }));
  expect(onAnswer).toHaveBeenCalledWith("block");
  fireEvent.click(screen.getByRole("button", { name: "Room with a missing door" }));
  expect(onAnswer).toHaveBeenLastCalledWith("room");
});

test("area: a picture from the server is shown instead of the outline", () => {
  show({ ...area, ...({ image: "data:image/png;base64,AAAA" } as object) } as Question);
  expect(screen.getByRole("img", { name: "The area, cut from your sketch" })).toBeInTheDocument();
  expect(screen.queryByRole("img", { name: "Outline of the area" })).not.toBeInTheDocument();
});

test("any other question gets a button per option and a skip", () => {
  const onAnswer = show(fixes);
  fireEvent.click(screen.getByRole("button", { name: "Move X 3 m right" }));
  expect(onAnswer).toHaveBeenCalledWith("move_x");
  fireEvent.click(screen.getByRole("button", { name: "Skip" }));
  expect(onAnswer).toHaveBeenLastCalledWith("skip");
});

test("while sending the buttons are disabled", () => {
  show(area, { sending: true });
  expect(screen.getByRole("button", { name: "Solid block" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Room with a missing door" })).toBeDisabled();
});

test("a failed send keeps the dialog open with an error and the choices", () => {
  show(letters, { failed: true });
  expect(screen.getByRole("alert")).toHaveTextContent("Couldn't send your answer. Try again.");
  expect(screen.getByText("Still missing: B")).toBeInTheDocument();
});

test("pressing Escape asks to hide the dialog; a click outside does not", () => {
  const onOpenChange = vi.fn();
  show(area, { onOpenChange });
  fireEvent.pointerDown(document.body);
  fireEvent.click(document.body);
  expect(onOpenChange).not.toHaveBeenCalled();
  fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
  expect(onOpenChange).toHaveBeenCalledWith(false, expect.anything());
});

test("letters: with fewer than three marks A, B and X can't all be set, only the stop is left", () => {
  const two = { ...letters, options: letters.options.slice(0, 2) } as Question;
  const onAnswer = show(two);
  expect(screen.getByRole("button", { name: "Send answer" })).toBeDisabled();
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
  expect(screen.getByRole("img", { name: "Outline of the area" })).toBeInTheDocument();
  expect(screen.getByText("solid block")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Leave it as drawn" }));
  expect(onAnswer).toHaveBeenCalledWith("skip");
});

test("outside: draws the ground, its walls and the dashed gap, and sends the chosen id", () => {
  const onAnswer = show(outside);
  expect(screen.getByRole("heading", { name: outside.question })).toBeInTheDocument();
  expect(screen.getAllByText(/outside the map\?/)).toHaveLength(1); // the server's text, not repeated
  const picture = screen.getByRole("img", { name: "The ground behind the gap" });
  expect(picture.querySelectorAll("[data-testid=gap]")).toHaveLength(1);
  expect(picture.querySelectorAll("[data-testid=wall]")).toHaveLength(2);
  expect(screen.getByText("About 147 m²")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Outside the map" }));
  expect(onAnswer).toHaveBeenCalledWith("outside");
  fireEvent.click(screen.getByRole("button", { name: "Part of the map" }));
  expect(onAnswer).toHaveBeenLastCalledWith("map");
  fireEvent.click(screen.getByRole("button", { name: "Skip" }));
  expect(onAnswer).toHaveBeenLastCalledWith("skip");
});

test("outside clash: the server's note, the ground called outside outlined, one button per change", () => {
  const other = [[20, 34], [30, 34], [30, 40]];
  const clash = {
    ...outside,
    interrupt_id: "q-clash",
    question: "Your answers clash: is the tinted ground outside the map after all?",
    ...({ kind: "outside_clash", note: "You said it is part of the map, but markers can reach it only through the 51 m² of ground you called outside (outlined). Skip leaves it off the map." } as object),
    options: [
      { id: "outside", label: "Outside the map", area: { ...outsideArea, others: [{ polygon: other, area_m2: 51.25 }, { polygon: other, area_m2: 48.25, label: "48.3\u00a0m²" }] } },
      { id: "map:1", label: "Keep the 51 m² on the map" },
    ],
  } as Question;
  const onAnswer = show(clash);
  expect(screen.getByText(/^You said it is part of the map/)).toBeInTheDocument();
  expect(screen.queryByText(/nothing you drew changes/)).not.toBeInTheDocument();
  const picture = screen.getByRole("img", { name: "The ground behind the gap" });
  expect(picture.querySelectorAll("[data-testid=other-area]")).toHaveLength(2);
  expect(picture).toHaveTextContent("51 m²"); // whitespace normalised: the label has a no-break space
  expect(picture).toHaveTextContent("48.3 m²"); // the server's label, as on its button
  fireEvent.click(screen.getByRole("button", { name: "Keep the 51 m² on the map" }));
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
  expect(screen.getByRole("button", { name: "Outside the map" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Part of the map" })).toBeDisabled();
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

const fixRound = fixture.round1 as unknown as Question;

test("fix round: the stub question shows cards, and approving sends the option id", () => {
  const onAnswer = show(fixRound);
  expect(screen.getByText("Fix round 1 of 4: Spawns")).toBeInTheDocument();
  expect(screen.getAllByTestId("fix-card")).toHaveLength(2);
  fireEvent.click(screen.getAllByRole("button", { name: "Approve" })[0]);
  expect(onAnswer).toHaveBeenCalledWith("move_spawn_b");
});

test("fix round: a question without maps and numbers still works as plain choices", () => {
  const bare = { ...fixRound, options: fixRound.options.map(({ id, label }) => ({ id, label })) };
  show(bare);
  expect(screen.queryByTestId("fix-card")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Move spawn B 4 m up" })).toBeInTheDocument();
});
