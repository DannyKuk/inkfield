import { fireEvent, render, screen } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { beforeEach, expect, test, vi } from "vitest";
import { themeInitScript } from "@/lib/theme";
import { ThemeToggle } from "./theme-toggle";

beforeEach(() => {
  document.documentElement.classList.remove("dark");
  document.body.innerHTML = "";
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

// The script adds a document listener that cannot be removed, so this is the only test that runs it.
test("a click on the server's markup, before React has loaded, switches the theme and saves it, both ways", () => {
  const saved: string[] = [];
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: (_: string, value: string) => saved.push(value) });
  vi.stubGlobal("matchMedia", () => ({ matches: false }));
  document.body.innerHTML = renderToString(<ThemeToggle />); // no handlers, as before hydration
  new Function(themeInitScript)();
  const button = screen.getByRole("button", { name: /light and dark theme/ });
  expect(button).not.toHaveAttribute("data-ready");
  fireEvent.click(button);
  expect(document.documentElement).toHaveClass("dark");
  fireEvent.click(button);
  expect(document.documentElement).not.toHaveClass("dark");
  expect(saved).toEqual(["dark", "light"]);
});

test("once the toggle has loaded its code a click switches the theme once", () => {
  vi.stubGlobal("localStorage", { getItem: () => null, setItem: () => {} });
  render(<ThemeToggle />);
  fireEvent.click(screen.getByRole("button", { name: /light and dark theme/ }));
  expect(document.documentElement).toHaveClass("dark");
});
