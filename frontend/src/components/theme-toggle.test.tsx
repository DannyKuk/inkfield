import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { themeInitScript } from "@/lib/theme";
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

test("a click before the page has loaded its code still switches the theme, once", () => {
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  const { unmount } = render(<ThemeToggle />);
  const button = screen.getByRole("button", { name: /light and dark theme/ });
  button.removeAttribute("data-ready"); // as in the server's markup, before React has hydrated it
  new Function(themeInitScript)();
  fireEvent.click(button); // the script's listener and React's handler both see this one click
  expect(document.documentElement).toHaveClass("dark");
  unmount();
});
