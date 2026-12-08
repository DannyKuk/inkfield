import { act, render, screen } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { EvalsPage } from "./evals-page";

const html = "<!doctype html><html><head><title>Inkfield evals</title></head><body>x</body></html>";

afterEach(() => document.documentElement.classList.remove("dark"));

test("shows the page in an iframe and carries the theme into it, also when the app switches", async () => {
  document.documentElement.classList.add("dark");
  render(<EvalsPage html={html} />);
  const frame = screen.getByTitle("Evals") as HTMLIFrameElement;
  expect(frame.getAttribute("srcdoc")).toContain("Inkfield evals");
  expect(frame.contentDocument?.documentElement.dataset.theme).toBe("dark");
  await act(async () => {
    document.documentElement.classList.remove("dark");
  });
  expect(frame.contentDocument?.documentElement.dataset.theme).toBe("light");
});
