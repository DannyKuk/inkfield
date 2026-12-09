import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
const pathname = vi.hoisted(() => ({ value: "/" }));
vi.mock("next/navigation", () => ({ usePathname: () => pathname.value }));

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

test("the Usage link follows Evals and comes before the page's own buttons", () => {
  render(
    <SiteHeader>
      <button>Own</button>
    </SiteHeader>,
  );
  const evals = screen.getByRole("link", { name: "Evals" });
  const usage = screen.getByRole("link", { name: "Usage" });
  expect(usage.getAttribute("href")).toBe("/usage");
  expect(usage.className).toContain("h-7");
  expect(evals.compareDocumentPosition(usage) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(usage.compareDocumentPosition(screen.getByRole("button", { name: "Own" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

test("only the link of the current page is marked active", () => {
  pathname.value = "/usage";
  render(<SiteHeader />);
  expect(screen.getByRole("link", { name: "Usage" }).getAttribute("aria-current")).toBe("page");
  expect(screen.getByRole("link", { name: "Evals" }).getAttribute("aria-current")).toBeNull();
  expect(screen.getByRole("link", { name: "Usage" }).className).toContain("bg-primary");
  expect(screen.getByRole("link", { name: "Evals" }).className).not.toContain("bg-primary");
  pathname.value = "/";
});
