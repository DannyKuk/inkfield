import { fireEvent, render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import { RuleList } from "@/components/rule-list";
import { RuleDot } from "@/components/ink-notes";
import { useRuleLight } from "@/lib/rule-light";
import type { RuleResult } from "@/lib/api";
import { RunView } from "./run-view";

// Stand-ins for the model's dot and the plan sheet's rules: they only share what the run view gives them.
function ModelDot() {
  const { lit, setLit } = useRuleLight();
  return <RuleDot dot={{ key: "d", id: 4, name: "Cover", kind: "must", x: 1, y: 1 }} picked={false} lit={lit === 4} onLight={setLit} />;
}
vi.mock("@/components/three-panel", () => ({ ThreePanel: () => <ModelDot /> }));
vi.mock("@/components/map-panel", () => ({
  BotsPanel: () => null,
  MapPanel: () => <RuleList check={{ rules: [RULE] }} picked={null} onPick={() => {}} />,
}));
vi.mock("@/lib/use-run-events", () => ({ useRunEvents: () => ({ state: "open", events: [], question: null, ended: null, error: null }) }));
vi.mock("@/lib/webgl", () => ({ useWebgl: () => true }));

const RULE: RuleResult = {
  id: 4,
  name: "Cover",
  kind: "must",
  passed: false,
  value: 1,
  threshold: 2,
  unit: "m",
  explanation: "",
  location: [[1, 1]],
};

test("in the run view a dot lights its Rules row, and a row lights its dot", () => {
  render(<RunView runId="r1" />);
  const dot = screen.getByRole("button", { name: /^Rule 4 is here/ });
  const row = screen.getByRole("button", { name: /^Rule 4: Cover/ });
  fireEvent.pointerEnter(dot);
  expect(row).toHaveAttribute("data-lit", "true");
  fireEvent.pointerLeave(dot);
  expect(row).toHaveAttribute("data-lit", "false");
  fireEvent.focus(row);
  expect(dot).toHaveAttribute("data-lit", "true");
});
