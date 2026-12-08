import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { SiteHeader } from "./site-header";

test("the header links to the evals page, before the page's own buttons", () => {
  render(
    <SiteHeader>
      <button>Own</button>
    </SiteHeader>,
  );
  const evals = screen.getByRole("link", { name: "Evals" });
  expect(evals.getAttribute("href")).toBe("/evals");
  expect(evals.compareDocumentPosition(screen.getByRole("button", { name: "Own" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});
