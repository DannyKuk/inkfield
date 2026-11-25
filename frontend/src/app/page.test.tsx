import { render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import Home from "./page";

test("home page shows the app name and a button", () => {
  render(<Home />);
  expect(screen.getByText("Map prototyper")).toBeInTheDocument();
  expect(screen.getByRole("button")).toBeInTheDocument();
});
