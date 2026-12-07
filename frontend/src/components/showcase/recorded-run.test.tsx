import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { loadBundles } from "@/lib/showcase/load";
import { RecordedRun } from "./recorded-run";

const [bundle] = loadBundles();

test("shows the saved run's final map in 2D, labelled as recorded", () => {
  render(<RecordedRun bundle={bundle} />);
  expect(screen.getByText("Recorded run")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: bundle.title })).toBeInTheDocument();
  const step = bundle.steps[bundle.steps.length - 1];
  expect(screen.getByTestId("map-2d")).toHaveAttribute("viewBox", `0 0 ${step.layout.size_m[0]} ${step.layout.size_m[1]}`);
  expect(document.querySelectorAll('[data-kind="wall"]')).toHaveLength(step.layout.walls.length);
  expect(screen.getByText("Rules: 9 of 11 hold")).toBeInTheDocument();
});

test("a failed rule's marker picks it and shows its note", () => {
  render(<RecordedRun bundle={bundle} />);
  const marker = document.querySelector('[data-kind="rule-marker"][data-rule="3"]')!;
  fireEvent.click(marker);
  expect(marker).toHaveAttribute("aria-pressed", "true");
  expect(document.querySelector('[data-kind="rule-note"]')).toHaveTextContent("rule 3");
});
