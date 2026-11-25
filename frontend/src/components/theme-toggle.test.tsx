import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { ThemeToggle } from "./theme-toggle";

beforeEach(() => {
  document.documentElement.classList.remove("dark");
  vi.unstubAllGlobals();
});

test("the toggle still switches the theme when storage is blocked", () => {
  vi.stubGlobal("localStorage", {
    setItem: () => {
      throw new Error("blocked");
    },
  });
  render(<ThemeToggle />);
  fireEvent.click(screen.getByRole("button", { name: /light and dark theme/ }));
  expect(document.documentElement).toHaveClass("dark");
});
