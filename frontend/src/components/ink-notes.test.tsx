import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { NoteChip } from "./ink-notes";
import type { InkNote } from "@/lib/ink-notes";

const NOTE: InkNote = { id: 2, text: "2. Spawns can't see each other", kind: "must", x: 10, y: 10 };

test("the note is a button in handwriting that names its rule", () => {
  render(<NoteChip note={NOTE} picked={false} />);
  const button = screen.getByRole("button", { name: "Rule 2: Spawns can't see each other (must)" });
  expect(button).toHaveTextContent("2. Spawns can't see each other");
  expect(button).toHaveClass("hand-note", "bg-card");
  expect(button).toHaveAttribute("aria-pressed", "false");
});

test("clicking it picks its rule; a picked note says so", () => {
  const onPick = vi.fn();
  const { rerender } = render(<NoteChip note={NOTE} picked={false} onPick={onPick} />);
  fireEvent.click(screen.getByRole("button"));
  expect(onPick).toHaveBeenCalledWith(2);
  rerender(<NoteChip note={NOTE} picked onPick={onPick} />);
  expect(screen.getByRole("button")).toHaveAttribute("aria-pressed", "true");
});

test("pressing it does not start an orbit drag", () => {
  const outer = vi.fn();
  render(
    <div onPointerDown={outer}>
      <NoteChip note={NOTE} picked={false} />
    </div>,
  );
  fireEvent.pointerDown(screen.getByRole("button"));
  expect(outer).not.toHaveBeenCalled();
});

test("a suggestion is toned apart from a must", () => {
  render(<NoteChip note={{ ...NOTE, kind: "suggest" }} picked={false} />);
  expect(screen.getByRole("button")).toHaveClass("border-should");
});
