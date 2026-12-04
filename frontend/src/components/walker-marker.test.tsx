import { act, render, screen } from "@testing-library/react";
import { expect, test } from "vitest";
import { WalkerMarker } from "@/components/walker-marker";
import { WalkerProvider, useWalkerReport } from "@/lib/walker";

const reports: Parameters<NonNullable<ReturnType<typeof useWalkerReport>>>[0][] = [];

function Hook() {
  const report = useWalkerReport();
  return <button onClick={() => report?.(reports.shift() ?? null)}>report</button>;
}

function setup() {
  return render(
    <WalkerProvider>
      <Hook />
      <svg>
        <WalkerMarker size={[80, 60]} />
      </svg>
    </WalkerProvider>,
  );
}

test("nothing is drawn until a walker is reported, and again after they stop", () => {
  const { container } = setup();
  expect(container.querySelector("[data-kind=walker]")).toBeNull();
  reports.push({ x: 18.1, y: 25.9, heading: -90 });
  act(() => screen.getByText("report").click());
  const marker = container.querySelector("[data-kind=walker]");
  expect(marker).toHaveAttribute("transform", "translate(18.1 25.9) rotate(-90)");
  act(() => screen.getByText("report").click());
  expect(container.querySelector("[data-kind=walker]")).toBeNull();
});
