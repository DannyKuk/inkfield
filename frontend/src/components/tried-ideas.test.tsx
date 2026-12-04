import { render, screen, within } from "@testing-library/react";
import { expect, test } from "vitest";
import type { TriedIdea } from "@/lib/api";
import { TriedIdeas } from "./tried-ideas";

const tried: TriedIdea[] = [
  { idea: "Move the cover right of X left by 1.2 m", code: "keep_out", reason: "Refused: the changed cover right of X would sit 3.1 m from X, under the 4 m minimum." },
  { idea: "Add a low cover 2 x 2 m, 7 m from spawn B", code: "no_better", reason: "Tested with the bots: no better than now (no fewer failing rules, under 3 points fairer)." },
];

test("a closed fold named What the agent tried, with each idea and why", () => {
  render(<TriedIdeas tried={tried} />);
  const fold = screen.getByText("What the agent tried").closest("details");
  expect(fold).not.toHaveAttribute("open");
  const items = within(screen.getByRole("list", { name: "Ideas the agent tried" })).getAllByRole("listitem");
  expect(items).toHaveLength(2);
  expect(items[0]).toHaveTextContent("Move the cover right of X left by 1.2 m");
  expect(items[0]).toHaveTextContent("Refused: the changed cover right of X would sit 3.1 m from X, under the 4 m minimum.");
});

test("the reason codes are for tests and logs, never on screen", () => {
  const { container } = render(<TriedIdeas tried={tried} />);
  expect(container).not.toHaveTextContent("keep_out");
  expect(container).not.toHaveTextContent("no_better");
});

test("ideas past the listed ones are a count", () => {
  const { rerender } = render(<TriedIdeas tried={tried} more={3} />);
  expect(screen.getByText("and 3 more ideas")).toBeInTheDocument();
  rerender(<TriedIdeas tried={tried} more={1} />);
  expect(screen.getByText("and 1 more idea")).toBeInTheDocument();
});

test("nothing is shown for a round that kept none, or an old one without the field", () => {
  const { container, rerender } = render(<TriedIdeas tried={[]} more={2} />);
  expect(container).toBeEmptyDOMElement();
  rerender(<TriedIdeas />);
  expect(container).toBeEmptyDOMElement();
});
