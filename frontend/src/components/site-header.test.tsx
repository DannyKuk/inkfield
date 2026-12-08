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

test("the logo links back to the start page", () => {
  render(<SiteHeader />);
  expect(screen.getByRole("link", { name: "Inkfield" }).getAttribute("href")).toBe("/");
});

test("the header's buttons are all the small size", () => {
  render(<SiteHeader />);
  expect(screen.getByRole("link", { name: "Evals" }).className).toContain("h-7");
  expect(screen.getByRole("button", { name: "Switch between light and dark theme" }).className).toContain("h-7");
});
