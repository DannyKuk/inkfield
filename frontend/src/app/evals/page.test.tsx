import { render, screen } from "@testing-library/react";
import { mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { afterEach, expect, test, vi } from "vitest";
import Evals from "./page";

vi.mock("next/navigation", () => ({ usePathname: () => "/evals", useRouter: () => ({ push: vi.fn() }) }));

afterEach(() => vi.restoreAllMocks());

test("finds the committed page from frontend/ (the parent docs folder)", async () => {
  const el = (await Evals()) as { props: { html: string } };
  expect(el.props.html).toContain("Inkfield evals");
});

test("shows a plain note under the header when the file is missing", async () => {
  vi.spyOn(process, "cwd").mockReturnValue(mkdtempSync(path.join(tmpdir(), "evals-")));
  render(await Evals());
  expect(screen.getByText("The eval page isn't available here.")).toBeTruthy();
});
