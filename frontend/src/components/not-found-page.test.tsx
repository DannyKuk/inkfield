import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import NotFound from "@/app/not-found";
import { NotFoundPage } from "./not-found-page";

test("says the page doesn't exist and links back to New map", () => {
  render(<NotFoundPage />);
  expect(screen.getByRole("heading", { name: "This page doesn't exist" })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "New map" })).toHaveAttribute("href", "/");
});

test("the app's not-found route renders the same page", () => {
  render(<NotFound />);
  expect(screen.getByRole("heading", { name: "This page doesn't exist" })).toBeInTheDocument();
});
