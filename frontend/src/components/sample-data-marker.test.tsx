import { render, screen } from "@testing-library/react";
import { expect, test, vi } from "vitest";
import type { Question } from "@/lib/api";
import fixture from "@/lib/fix-round.fixture.json";
import { QuestionDialog } from "./question-dialog";
import { RunDataNotice, SAMPLE_DATA } from "./sample-data-marker";

const round = fixture.round1 as unknown as Question;
const letters: Question = { interrupt_id: "q-l", round: 0, question: "Which letters?", skip: "skip", options: [{ id: "a", label: "A" }] };

const dialog = (question: Question, sampleData: boolean) =>
  render(<QuestionDialog question={question} open onOpenChange={() => {}} sending={false} failed={false} onAnswer={() => {}} sampleData={sampleData} />);

test("the header marks stub fix rounds in red", () => {
  render(<RunDataNotice data={{ fix_rounds: "stub", model_mode: "live" }} />);
  expect(screen.getByText(SAMPLE_DATA)).toBeInTheDocument();
  expect(screen.queryByText("Replayed model answers")).not.toBeInTheDocument();
});

test("replayed model answers get a quiet note, also with real fix rounds", () => {
  render(<RunDataNotice data={{ fix_rounds: "luna", model_mode: "replay" }} />);
  expect(screen.getByText("Replayed model answers")).toBeInTheDocument();
  expect(screen.queryByText(SAMPLE_DATA)).not.toBeInTheDocument();
});

test("a real run shows nothing in the header", () => {
  const { container } = render(<RunDataNotice data={{ fix_rounds: "luna", model_mode: "live" }} />);
  expect(container).toBeEmptyDOMElement();
  const unknown = render(<RunDataNotice data={null} />);
  expect(unknown.container).toBeEmptyDOMElement();
});

test("a stub round's dialog says the cards are not checked, a real round's does not", () => {
  const { unmount } = dialog(round, true);
  expect(screen.getByText(SAMPLE_DATA)).toBeInTheDocument();
  unmount();
  dialog(round, false);
  expect(screen.queryByText(SAMPLE_DATA)).not.toBeInTheDocument();
});

test("a question that is not a fix round has no marker", () => {
  dialog(letters, true);
  expect(screen.queryByText(SAMPLE_DATA)).not.toBeInTheDocument();
});

test("the demo hides the replay note: every saved run is one", () => {
  vi.stubEnv("NEXT_PUBLIC_DEMO", "on");
  const { container } = render(<RunDataNotice data={{ fix_rounds: "luna", model_mode: "replay" }} />);
  expect(container).toBeEmptyDOMElement();
  vi.unstubAllEnvs();
});
