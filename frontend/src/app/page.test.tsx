import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test } from "vitest";
import Home from "./page";

beforeEach(() => {
  document.documentElement.classList.remove("dark");
  localStorage.clear();
});

test("shell shows the header, the five stages and both map panels", () => {
  render(<Home />);
  expect(screen.getByRole("heading", { name: "Map prototyper" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "New map" })).toBeInTheDocument();
  for (const stage of ["Read", "Check", "Playtest", "Fix rounds", "Scene"]) {
    expect(screen.getByText(stage)).toBeInTheDocument();
  }
  expect(screen.getByLabelText("2D map")).toBeInTheDocument();
  expect(screen.getByLabelText("3D map")).toBeInTheDocument();
});

test("below md the tabs switch which panel is shown", () => {
  render(<Home />);
  const panel2d = screen.getByLabelText("2D map");
  const panel3d = screen.getByLabelText("3D map");
  expect(panel2d).toHaveClass("flex");
  expect(panel3d).toHaveClass("hidden");
  fireEvent.click(screen.getByRole("tab", { name: "3D map" }));
  expect(panel3d).toHaveClass("flex");
  expect(panel2d).toHaveClass("hidden");
});

test("the theme button toggles the dark class and remembers the choice", () => {
  render(<Home />);
  const button = screen.getByRole("button", { name: /light and dark theme/ });
  fireEvent.click(button);
  expect(document.documentElement).toHaveClass("dark");
  expect(localStorage.getItem("theme")).toBe("dark");
  fireEvent.click(button);
  expect(document.documentElement).not.toHaveClass("dark");
  expect(localStorage.getItem("theme")).toBe("light");
});
