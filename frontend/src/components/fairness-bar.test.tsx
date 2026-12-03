import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { FairnessBar, FairnessKey, barWord, fairness, percent } from "./fairness-bar";

test.each([
  [0.5, "Fair"],
  [0.45, "Fair"],
  [0.55, "Fair"],
  [0.542, "Fair"],
  [0.5501, "Leans A"],
  [0.69, "Leans A"],
  [0.4499, "Leans B"],
  [0.272, "Leans B"],
  [null, null],
])("a win share of %s reads %s", (rate, word) => {
  expect(fairness(rate)).toBe(word);
});

test("one decimal; outside the band, more until the number is outside it too, so it never contradicts the word", () => {
  expect(percent(0.531)).toBe("53.1");
  expect(percent(0.5)).toBe("50.0");
  expect(percent(0.55)).toBe("55.0"); // on the edge is fair
  expect(percent(0.45)).toBe("45.0");
  expect(percent(0.549996)).toBe("55.0"); // fair, and 55.0 is fair too
  expect(percent(0.55004)).toBe("55.004");
  expect(percent(0.5504)).toBe("55.04");
  expect(percent(0.4496)).toBe("44.96");
  expect(percent(1795 / 3989)).toBe("44.999"); // 0.449987
  for (const rate of [1795 / 3989, 0.55004, 0.5500001, 0.4499999, 0.44999999999]) {
    const shown = Number(percent(rate)) / 100;
    expect(fairness(shown), `${rate} shown as ${percent(rate)}`).toBe(fairness(rate));
  }
});

test("a rate just outside the band shows a number outside it next to its word", () => {
  render(<FairnessBar label="Team A wins" rate={1795 / 3989} interval={[0.434, 0.465]} />);
  expect(screen.getByText("Leans B")).toBeInTheDocument();
  expect(screen.getByText("44.999%")).toBeInTheDocument();
});

const part = (name: string) => document.querySelector(`[data-part="${name}"]`) as HTMLElement;

test("a fair share whose range misses 50%: word, rate and range, and the bar shows the fair band", () => {
  render(<FairnessBar label="Team A wins" rate={0.542} interval={[0.526, 0.557]} />);
  expect(screen.getByText("Team A wins")).toBeInTheDocument();
  expect(screen.getByText("Fair")).toBeInTheDocument();
  expect(screen.getByText("54.2%")).toBeInTheDocument();
  expect(screen.getByText("likely 52.6-55.7%")).toBeInTheDocument();
  expect(part("fair").style.left).toBe("45%");
  expect(part("fair").style.width).toBe("10%");
  expect(part("even").style.left).toBe("50%");
  expect(part("range").style.left).toBe("52.6%");
  expect(part("rate").style.left).toBe("54.2%");
});

test("an unfair share leans to the side that wins", () => {
  const { rerender } = render(<FairnessBar label="Team A wins" rate={0.69} interval={[0.652, 0.726]} />);
  expect(screen.getByText("Leans A")).toBeInTheDocument();
  rerender(<FairnessBar label="Sides swapped" rate={0.272} interval={[0.238, 0.309]} />);
  expect(screen.getByText("Leans B")).toBeInTheDocument();
  expect(screen.getByText("27.2%")).toBeInTheDocument();
});

test("no decided rounds: no word, no dot, the band still there", () => {
  render(<FairnessBar label="Team A wins" rate={null} interval={null} />);
  expect(screen.getByText("no decided rounds")).toBeInTheDocument();
  expect(part("rate")).toBeNull();
  expect(part("range")).toBeNull();
  expect(part("fair")).not.toBeNull();
});

test("the key says what 50%, the fair band and the range mean", () => {
  render(<FairnessKey rounds={600} />);
  expect(screen.getByText(/50% is even\. Fair is 45-55%.*likely sits after 600 rounds\./)).toBeInTheDocument();
});

test("a borderline bar says Borderline instead of Fair or Leans, and keeps its number, range and dot", () => {
  const { rerender } = render(<FairnessBar label="Sides swapped" rate={0.462} interval={[0.447, 0.478]} borderline />);
  expect(screen.getByText("Borderline")).toBeInTheDocument();
  expect(screen.queryByText("Fair")).not.toBeInTheDocument();
  expect(screen.getByText("46.2%")).toBeInTheDocument();
  expect(screen.getByText("likely 44.7-47.8%")).toBeInTheDocument();
  expect(part("rate").style.left).toBe("46.2%");
  rerender(<FairnessBar label="Sides swapped" rate={0.449} interval={[0.434, 0.465]} borderline />);
  expect(screen.getByText("Borderline")).toBeInTheDocument();
  expect(screen.queryByText("Leans B")).not.toBeInTheDocument();
  rerender(<FairnessBar label="Sides swapped" rate={0.462} interval={[0.447, 0.478]} />);
  expect(screen.getByText("Fair")).toBeInTheDocument();
});

test("a bar with no decided round is never borderline", () => {
  expect(barWord(null, true)).toBeNull();
  expect(barWord(0.5, true)).toBe("Borderline");
  expect(barWord(0.5)).toBe("Fair");
});
