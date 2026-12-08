import { render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";
import { AppShell } from "./app-shell";
import { StageTimeline } from "./stage-timeline";
import { useReportClearance } from "@/lib/model-clearance";
import { applyRealCss } from "@/test/real-css";

const gl = vi.hoisted(() => ({ on: true }));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => gl.on }));
beforeEach(() => {
  gl.on = true;
});

const slots = {
  timeline: <p>stages</p>,
  viewer: <p>model</p>,
  plan: <p>plan</p>,
  bots: <p>bots</p>,
  history: <p>history</p>,
};

test("every slot is shown once, in reading order: stages, model, tray, plan, bots, history", () => {
  render(<AppShell {...slots} tray={<p>tray</p>} />);
  const order = ["stages", "model", "tray", "plan", "bots", "history"].map((text) => screen.getByText(text));
  for (let i = 1; i < order.length; i++) {
    expect(order[i - 1].compareDocumentPosition(order[i]) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  }
});

test("the model fills the view from the header down, and a tray changes nothing about it", () => {
  const { rerender } = render(<AppShell {...slots} />);
  const main = screen.getByRole("main");
  expect(main).toHaveAttribute("data-layout", "model");
  // Behind everything, in its own layer: the strip and the sheets float over it.
  const model = screen.getByRole("region", { name: "3D model" });
  expect(model).toHaveClass("isolate", "wide:[grid-area:1/1/-1/-1]", "wide:-my-4");
  const modelClass = model.className;
  const mainClass = main.className;

  rerender(<AppShell {...slots} tray={<p>tray</p>} />);
  expect(main).toHaveAttribute("data-layout", "model");
  expect(screen.getByRole("region", { name: "3D model" }).className).toBe(modelClass);
  expect(main.className).toBe(mainClass);
});

test("the tray floats at the bottom centre of the model as a card of its own width", () => {
  render(<AppShell {...slots} tray={<p>tray</p>} />);
  const tray = screen.getByText("tray").parentElement!;
  expect(tray).toHaveClass("pointer-events-none", "wide:[grid-area:tray]", "wide:self-end", "wide:justify-self-center", "wide:max-w-[40rem]");
});

test("the strip floats at the top centre, in the middle column between the sheets, and tells the toolbar its width", () => {
  render(<AppShell {...slots} />);
  const strip = screen.getByRole("region", { name: "Stage timeline" });
  expect(strip).toHaveClass("z-20", "wide:[grid-area:stages]", "pointer-events-none");
  expect(strip).not.toHaveClass("min-h-23");
  expect(screen.getByRole("main").style.getPropertyValue("--strip-w")).toBe("30rem");
});

test("the middle column never gets narrower than the strip, so all five steps show at 1100 px", () => {
  render(<AppShell {...slots} />);
  expect(screen.getByRole("main").className).toContain("wide:grid-cols-[minmax(17rem,22rem)_minmax(var(--strip-w),1fr)_minmax(16rem,20rem)]");
});

test("over the model only the step cards take clicks: the section and the strip around them let drags through", async () => {
  render(<AppShell {...slots} timeline={<StageTimeline events={[]} state="reconnecting" />} />);
  // The real stylesheet: the cascade between the section's and the strip's own rules is what this is about.
  await applyRealCss(document.body);
  const clicks = (el: Element) => getComputedStyle(el).pointerEvents;
  const nav = screen.getByRole("navigation", { name: "Stages" });
  expect(clicks(screen.getByRole("region", { name: "Stage timeline" }))).toBe("none");
  expect(clicks(nav.parentElement!)).toBe("none");
  expect(clicks(nav)).toBe("auto");
  expect(clicks(screen.getByText("Connection lost, reconnecting…").closest("p")!)).toBe("auto");
  // The sheets still take clicks as a whole child, as before.
  expect(clicks(screen.getByText("plan").parentElement!)).toBe("none");
  expect(clicks(screen.getByText("plan"))).toBe("auto");
});

test("the plan and the bots span down from the strip's row", () => {
  render(<AppShell {...slots} />);
  expect(screen.getByRole("main").className).toContain("[grid-template-areas:'plan_stages_bots'_'plan_tray_bots']");
});

function Toolbar({ left, right }: { left: number; right: number }) {
  useReportClearance(left, right);
  return <p>model</p>;
}

test("the sheets start below what the model reports (less the shell padding), never above one control row", () => {
  const { rerender } = render(<AppShell {...slots} viewer={<Toolbar left={224} right={48} />} />);
  const main = screen.getByRole("main");
  expect(main.style.getPropertyValue("--clear-left")).toBe("max(3rem, 208px)");
  expect(main.style.getPropertyValue("--clear-right")).toBe("max(3rem, 32px)");
  const plan = screen.getByText("plan").parentElement!;
  const bots = screen.getByText("bots").parentElement!;
  expect(plan).toHaveClass("wide:mt-(--clear-left)", "wide:max-h-[calc(100%-var(--clear-left))]");
  expect(bots).toHaveClass("wide:mt-(--clear-right)", "wide:max-h-[calc(100%-var(--clear-right))]");

  rerender(<AppShell {...slots} viewer={<Toolbar left={90} right={90} />} />);
  expect(main.style.getPropertyValue("--clear-left")).toBe("max(3rem, 74px)");
});

test("without a model the sheets start at the top again", () => {
  const { rerender } = render(<AppShell {...slots} viewer={<Toolbar left={224} right={80} />} />);
  rerender(<AppShell {...slots} viewer={undefined} />);
  expect(screen.getByRole("main").style.getPropertyValue("--clear-left")).toBe("max(3rem, 0px)");
});

test("a takeover keeps the stages and hides the rest without unmounting it", () => {
  render(<AppShell {...slots} tray={<p>tray</p>} takeover={<p>editor</p>} />);
  expect(screen.getByRole("main")).toHaveAttribute("data-layout", "takeover");
  expect(screen.getByText("stages")).toBeVisible();
  expect(screen.getByText("editor")).toBeVisible();
  for (const text of ["model", "tray", "plan", "bots", "history"]) {
    expect(screen.getByText(text)).not.toBeVisible();
  }
});

test("without WebGL the viewer slot is not rendered and a note says why", () => {
  gl.on = false;
  render(<AppShell {...slots} />);
  expect(screen.queryByText("model")).not.toBeInTheDocument();
  expect(screen.getByRole("note")).toHaveTextContent("needs WebGL");
});

test("the header links to the evals page, before New map", () => {
  render(<AppShell {...slots} />);
  const evals = screen.getByRole("link", { name: "Evals" });
  expect(evals.getAttribute("href")).toBe("/evals");
  expect(evals.compareDocumentPosition(screen.getByRole("link", { name: "New map" })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});
