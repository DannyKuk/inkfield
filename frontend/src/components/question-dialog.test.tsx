import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Question } from "@/lib/api";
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

test("no skip id means no Skip button on any form", () => {
  const { unmount } = render(
    <QuestionDialog question={{ ...fixes, skip: "" }} open onOpenChange={() => {}} sending={false} failed={false} onAnswer={() => {}} />,
  );
  expect(screen.queryByRole("button", { name: "Skip" })).not.toBeInTheDocument();
  unmount();
  show({ ...area, skip: "" });
  expect(screen.queryByRole("button", { name: "Leave it as drawn" })).not.toBeInTheDocument();
});
