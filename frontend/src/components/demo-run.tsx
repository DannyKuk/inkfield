"use client";

import Link from "next/link";
import { useEffect, useLayoutEffect, useState } from "react";
import { NotFoundPage } from "@/components/not-found-page";
import { RunView } from "@/components/run-view";
import { SiteHeader } from "@/components/site-header";
import { Sheet } from "@/components/sheet";
import { Button, buttonVariants } from "@/components/ui/button";
import { branchIndex, branchText, choiceLabel, stepText, type DemoPath, type DemoSketch } from "@/lib/demo";
import { announceDemoStep, loadDemoIndex, loadDemoPath, showDemoStep } from "@/lib/demo-api";
import { afterAnswer, backStep, chosenStart, demoChoice, nextStep, shownPlace, type DemoPlace } from "@/lib/demo-steps";

/** The place in the address: `#p=<branch choice>&i=<step>`, so a step can be linked to. */
function readHash(): { choice: string | null; step: number } {
  const query = new URLSearchParams(window.location.hash.slice(1));
  const step = Number(query.get("i"));
  return { choice: query.get("p"), step: Number.isInteger(step) && step > 0 ? step : 0 };
}

function writeHash({ choice, step }: { choice: string | null; step: number }) {
  const query = new URLSearchParams();
  if (choice) query.set("p", choice);
  query.set("i", String(step));
  window.history.replaceState(null, "", `#${query}`);
}

type Loaded = { sketch: DemoSketch; paths: Record<string, DemoPath> } | "missing" | null;

/** A saved run, step by step: Next moves on, a choice in the branch round switches to its own saved path. */
export function DemoRun({ sketch: sketchId }: { sketch: string }) {
  const [loaded, setLoaded] = useState<Loaded>(null);
  const [place, setPlace] = useState<DemoPlace & { epoch: number }>({ choice: null, step: 0, epoch: 0 });
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    const wanted = readHash();
    loadDemoIndex()
      .then(async (index) => {
        const sketch = index.sketches.find((s) => s.id === sketchId);
        if (!sketch) return current && setLoaded("missing");
        const known = wanted.choice && sketch.paths.includes(wanted.choice) ? wanted.choice : null;
        const first = await loadDemoPath(sketch, known ?? sketch.paths[0]);
        if (!current) return;
        // A choice is only made after the branch; a link to an earlier step starts before it.
        const choice = known && wanted.step > branchIndex(first) ? known : null;
        setLoaded({ sketch, paths: { [first.choice]: first } });
        setPlace({ choice, step: wanted.step, epoch: 0 });
      })
      .catch(() => current && setLoaded("missing"));
    return () => {
      current = false;
    };
  }, [sketchId]);

  const ready = loaded && loaded !== "missing" ? loaded : null;
  const path = ready ? ready.paths[place.choice ?? ready.sketch.paths[0]] ?? Object.values(ready.paths)[0] : null;
  const shown = path ? shownPlace(path, place) : { choice: null, step: 0 };
  const step = shown.step;
  // The store is set while rendering, so the run view's first render already reads this step.
  if (path) showDemoStep(sketchId, path, step);
  useLayoutEffect(() => {
    announceDemoStep();
    if (path) writeHash({ choice: place.choice, step });
  }, [path, step, place.choice]);

  if (loaded === "missing") return <NotFoundPage />;
  if (!ready || !path) {
    return (
      <div className="flex min-h-screen flex-col">
        <SiteHeader />
        <p className="p-6 text-sm text-muted-foreground">Loading the saved run…</p>
      </div>
    );
  }

  // A choice in the branch round, or another path from the end: its file first, then the step after the branch.
  async function choose(choice: string) {
    if (!ready) return;
    let chosen: DemoPath;
    try {
      chosen = ready.paths[choice] ?? (await loadDemoPath(ready.sketch, choice));
    } catch {
      setFailed(true); // the visitor stays on this step and can try again
      return;
    }
    setFailed(false);
    setLoaded({ ...ready, paths: { ...ready.paths, [choice]: chosen } });
    setPlace((now) => ({ ...chosenStart(chosen), epoch: now.epoch + 1 }));
  }

  const go = (to: DemoPlace) => {
    setFailed(false);
    setPlace((now) => ({ ...to, epoch: to.step < now.step || to.choice !== now.choice ? now.epoch + 1 : now.epoch }));
  };
  const back = backStep(path, shown);
  const next = nextStep(path, shown);
  const choice = demoChoice(ready.sketch, path, shown);
  const atBranch = !!choice?.branch;
  const { title, text } = stepText(path, step);
  const end = step === path.steps.length - 1;

  const bar = (
    <DemoBar
      title={title}
      text={text}
      count={`step ${step + 1} of ${path.steps.length}${place.choice ? "" : "+"}`}
      onBack={back ? () => go(back) : undefined}
      onNext={next && !atBranch ? () => go(next) : undefined}
      hint={atBranch ? (ready.sketch.paths.length > 1 ? "Pick a card or Skip to go on." : "Skip to go on.") : null}
      error={failed ? "That choice's saved run couldn't be loaded. Try again in a moment." : null}
    />
  );

  return (
    <RunView
      key={`${place.choice ?? "start"}:${place.epoch}`}
      runId={sketchId}
      demo={{
        bar,
        photo: path.steps[step].kind === "photo" ? ready.sketch.photo : null,
        choice,
        onAnswer: (given) => {
          const then = afterAnswer(ready.sketch, path, shown, given);
          if (then && "choose" in then) void choose(then.choose);
          else if (then) go(then.go);
        },
        end: end ? (
          <DemoEnd
            sketch={ready.sketch}
            path={path}
            onChoose={(choice) => void choose(choice)}
            onAgain={() => go({ choice: null, step: branchIndex(path) })}
          />
        ) : undefined,
      }}
    />
  );
}

/** The step's line with Back and Next, under the stage strip or on top of a question. */
function DemoBar({
  title,
  text,
  count,
  onBack,
  onNext,
  hint,
  error,
}: {
  title: string;
  text: string;
  count: string;
  onBack?: () => void;
  onNext?: () => void;
  hint: string | null;
  error: string | null;
}) {
  return (
    <div
      role="group"
      aria-label="Demo steps"
      className="pointer-events-auto flex w-full max-w-[40rem] flex-wrap items-center gap-x-3 gap-y-2 border border-foreground bg-card px-3 py-2 shadow-sheet-sm"
    >
      <p className="flex min-w-0 flex-1 basis-64 flex-col text-sm">
        <b className="font-semibold">{title}</b>
        <span className="text-muted-foreground">{text}</span>
        {hint && <span className="hand-note text-base">{hint}</span>}
        {error && (
          <span role="alert" className="text-destructive">
            {error}
          </span>
        )}
      </p>
      <span className="font-mono text-xs text-muted-foreground">{count}</span>
      <div className="flex gap-2">
        <Button variant="outline" size="sm" disabled={!onBack} onClick={onBack}>
          Back
        </Button>
        <Button size="sm" disabled={!onNext} onClick={onNext}>
          Next
        </Button>
      </div>
    </div>
  );
}

/** The last step: the branch round's other choices, and the way back. */
function DemoEnd({
  sketch,
  path,
  onChoose,
  onAgain,
}: {
  sketch: DemoSketch;
  path: DemoPath;
  onChoose: (choice: string) => void;
  onAgain: () => void;
}) {
  return (
    <Sheet title="The end of this path" meta={choiceLabel(path, path.choice)} className="w-full">
      <div className="flex flex-col gap-3 p-3.5 text-sm">
        <p>
          {branchText(sketch.branch_round, sketch.paths.length - 1)}
          {sketch.paths.length > 1 && " Each choice ends in its own scene."}
        </p>
        {sketch.paths.length > 1 && (
          <ul className="flex flex-wrap gap-2">
            {sketch.paths.map((choice) => (
              <li key={choice}>
                <Button
                  variant={choice === path.choice ? "default" : "outline"}
                  size="sm"
                  disabled={choice === path.choice}
                  className="h-auto max-w-full py-1 text-left whitespace-normal"
                  onClick={() => onChoose(choice)}
                >
                  {choiceLabel(path, choice)}
                </Button>
              </li>
            ))}
          </ul>
        )}
        <div className="flex flex-wrap gap-2">
          {sketch.paths.length > 1 && (
            <Button size="sm" onClick={onAgain}>
              Try another choice
            </Button>
          )}
          <Link href="/" className={buttonVariants({ variant: "outline", size: "sm" })}>
            Another sketch
          </Link>
        </div>
      </div>
    </Sheet>
  );
}
