"use client";

import { Maximize2, PencilLine } from "lucide-react";
import { useMemo, useState } from "react";
import { FairnessBar, percent } from "@/components/fairness-bar";
import { Map2d, MapLegend } from "@/components/map-2d";
import { RuleList } from "@/components/rule-list";
import { Sheet } from "@/components/sheet";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { Skeleton } from "@/components/ui/skeleton";
import { Toggle } from "@/components/ui/toggle";
import { WalkerMarker } from "@/components/walker-marker";
import type { Check, Playtest, RunEvent, RunVersion } from "@/lib/api";
import type { Layout } from "@/lib/layout";
import { pooledLean, withBotsRule } from "@/lib/fix-round";
import { currentCheck, currentPlaytest, layoutProblem } from "@/lib/map-2d";
import { deriveTimeline } from "@/lib/run-stages";
import type { RunResults } from "@/lib/use-run-results";
import { cn } from "@/lib/utils";

const EMPTY = "The map appears here once the sketch is read.";
const LOADING_DRAWN = "Loading the map…";

function Problem({ title, text, onRetry }: { title: string; text: string; onRetry?: () => void }) {
  return (
    <Alert variant="destructive">
      <AlertTitle>{title}</AlertTitle>
      <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
        <span>{text}</span>
        {onRetry && (
          <Button variant="outline" size="sm" onClick={onRetry}>
            Try again
          </Button>
        )}
      </AlertDescription>
    </Alert>
  );
}

// A section of a sheet under a rule, with the sheet's padding; with `rules`, under a Rules title row saying their state.
function Part({ children, rules }: { children: React.ReactNode; rules?: string }) {
  return (
    <>
      {rules && (
        <div className="flex items-baseline justify-between px-3.5 py-2.5">
          <h3 className="font-heading text-base font-semibold">Rules</h3>
          <span className="font-mono text-xs text-muted-foreground">{rules}</span>
        </div>
      )}
      <div className="border-t px-3.5 py-3">{children}</div>
    </>
  );
}

// The stage finished after the newest fix was applied or the map was edited (else a new run of it is still to come).
function stageAfterLastFix(events: readonly RunEvent[], stage: string): boolean {
  const last = (key: string) =>
    events.findLastIndex((e) => e.event === "stage_finished" && e.data.stage === key);
  const edited = events.findLastIndex((e) => e.event === "edited");
  return last(stage) > Math.max(last("apply"), last("apply_fence"), edited);
}

function useStages(events: readonly RunEvent[]) {
  const timeline = useMemo(() => deriveTimeline(events), [events]);
  return { timeline, stage: (key: string) => timeline.stages.find((s) => s.key === key)?.status };
}

/** The plan and rules sheet: the map from the layout, with the rule results on it once they match it. */
export function MapPanel({
  events,
  results,
  lockReason,
  onEdit,
  picked: pickedFromOutside,
  onPick: onPickOutside,
}: {
  events: readonly RunEvent[];
  results: RunResults;
  /** The picked rule, when the page keeps it (so the 3D notes can pick one too); with `onPick`. */
  picked?: number | null;
  onPick?: (id: number) => void;
  /** Why the map can't be edited now (an approval or a question waits); null or missing when it can. */
  lockReason?: string | null;
  /** Opens the editor on the given layout version. */
  onEdit?: (version: number) => void;
}) {
  const { stage } = useStages(events);
  const [ownPick, setOwnPick] = useState<number | null>(null);
  const picked = onPickOutside ? (pickedFromOutside ?? null) : ownPick;
  const [zonesOn, setZonesOn] = useState(false);
  const [large, setLarge] = useState(false);
  const pick = onPickOutside ?? ((id: number) => setOwnPick((now) => (now === id ? null : id)));

  const { layout } = results;
  const sheet = (body: React.ReactNode, meta?: string, actions?: React.ReactNode) => (
    <Sheet title="Plan" label="Plan and rules" meta={meta} actions={actions}>
      {body}
    </Sheet>
  );

  if (!layout.data) {
    if (layout.failed) {
      return sheet(
        <div className="p-3.5">
          <Problem title="The map couldn't be loaded" text="Check the connection and try again." onRetry={layout.retry} />
        </div>,
      );
    }
    const text = stage("read") === "skipped" ? LOADING_DRAWN : EMPTY; // a drawn map has no sketch
    const reading = layout.loading || stage("read") === "running" || stage("read") === "waiting";
    return sheet(
      <>
        <div className="p-3.5">
          {reading ? (
            <div className="flex flex-col gap-2" role="status" aria-label="Loading the map">
              <Skeleton className="aspect-4/3 w-full" />
              <p className="text-sm text-muted-foreground">{text}</p>
            </div>
          ) : (
            <div className="flex aspect-4/3 items-center justify-center border bg-[repeating-linear-gradient(135deg,var(--grid)_0_6px,transparent_6px_12px)] p-6 text-center">
              <p className="bg-card px-2 text-sm text-muted-foreground">{text}</p>
            </div>
          )}
        </div>
        <div className="flex items-baseline justify-between border-t px-3.5 py-2.5">
          <h3 className="font-heading text-base font-semibold">Rules</h3>
          <span className="font-mono text-xs text-muted-foreground">not yet</span>
        </div>
        <p className="border-t px-3.5 py-2.5 text-sm text-muted-foreground">Rules are checked after Read.</p>
      </>,
      "top view",
    );
  }

  const problem = layoutProblem(layout.data.layout);
  if (problem) {
    return sheet(
      <div className="p-3.5">
        <Problem title="The map couldn't be drawn" text={problem} />
      </div>,
    );
  }

  const newest = layout.data.versions.reduce<RunVersion | null>(
    (top, v) => (!top || v.version > top.version ? v : top),
    null,
  );
  const check = currentCheck(results.check.data, layout.data.versions);
  // A check made on an older layout is waiting to be redone: no markers until it is.
  const checkFailed = stage("check") === "failed" || (results.check.failed && !check);
  // Check is done and nothing is on its way, yet its results are for another layout: say so.
  const outOfDate =
    !check && !checkFailed && stageAfterLastFix(events, "check") && stage("check") === "done" && !results.check.loading && !layout.loading;
  const playtest = currentPlaytest(results.playtest.data, layout.data.versions);
  const shownZones = zonesOn && playtest ? playtest.kill_zones : undefined;
  const map = layout.data.layout;

  const rules = check ? (
    <RuleList check={{ rules: withBotsRule(check.rules, playtest) }} picked={picked} onPick={pick} />
  ) : outOfDate && !layout.failed ? (
    <Part rules="out of date">
      <Problem
        title="Rule results are out of date"
        text="They were made for an earlier version of the map."
        onRetry={() => {
          layout.retry();
          results.check.retry();
        }}
      />
    </Part>
  ) : checkFailed ? (
    <Part rules="failed">
      <Problem
        title="Rule check failed"
        text="The rules could not be checked. The map is shown without them."
        onRetry={results.check.failed ? results.check.retry : undefined}
      />
    </Part>
  ) : (
    !layout.failed && (
      <Part rules="checking">
        <div className="flex flex-col gap-2" role="status">
          <p className="text-sm text-muted-foreground">Checking rules…</p>
          <Skeleton className="h-3 w-full" />
          <Skeleton className="h-3 w-4/5" />
        </div>
      </Part>
    )
  );

  // The same tools on the small sheet and the large plan; they share one state.
  const tools = (inLarge: boolean) => (
    <span className="flex items-center gap-1">
      {playtest && (
        <Toggle variant="outline" size="sm" aria-label="Kill zones on the plan" pressed={zonesOn} onPressedChange={setZonesOn}>
          Kill zones
        </Toggle>
      )}
      <Button
        variant="ghost"
        size="sm"
        disabled={!!lockReason}
        aria-describedby={lockReason ? (inLarge ? "edit-locked-large" : "edit-locked") : undefined}
        onClick={() => {
          setLarge(false);
          onEdit?.(newest?.version ?? 1);
        }}
      >
        <PencilLine data-icon="inline-start" />
        Edit map
      </Button>
      {!inLarge && (
        <Button variant="ghost" size="icon-sm" aria-label="Open the plan large" onClick={() => setLarge(true)}>
          <Maximize2 />
        </Button>
      )}
    </span>
  );

  const drawing = (
    <PlanDrawing
      layout={map}
      check={check}
      killZones={shownZones}
      zonesShown={!!shownZones}
      picked={picked}
      onPick={pick}
    />
  );

  return (
    <>
      {sheet(
        // When the sheet is wide (the plan in the model's place), map and rules sit side by side.
        <div className="@container">
          <div className="@3xl:grid @3xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
            <div className="flex flex-col gap-2 p-3.5 @3xl:[&_svg[data-testid=map-2d]]:max-h-[70vh]">
              {layout.failed && (
                <Problem title="The map couldn't be refreshed" text="The map shown may be out of date." onRetry={layout.retry} />
              )}
              {newest && newest.version > 1 && (
                <p className="text-sm">
                  <span className="font-semibold">Map v{newest.version}</span>{" "}
                  <span className="text-muted-foreground">{newest.note}</span>
                </p>
              )}
              {drawing}
              {lockReason && (
                <p className="text-xs text-muted-foreground">
                  <span id="edit-locked">{lockReason}</span> to edit the map.
                </p>
              )}
            </div>
            <div className="border-t @3xl:border-t-0 @3xl:border-l">{rules}</div>
          </div>
        </div>,
        undefined,
        tools(false),
      )}
      <Dialog open={large} onOpenChange={setLarge}>
        <DialogContent className="max-h-[92vh] w-[min(72rem,96vw)] max-w-none overflow-y-auto sm:max-w-none">
          <div className="flex flex-wrap items-center gap-2 pr-8">
            <DialogTitle className="mr-auto">Plan</DialogTitle>
            {lockReason && (
              <span className="text-xs text-muted-foreground">
                <span id="edit-locked-large">{lockReason}</span> to edit the map.
              </span>
            )}
            {tools(true)}
          </div>
          <div className="grid gap-4 md:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
            {drawing}
            <div className="flex flex-col border">
              {rules}
              {playtest && (
                <Part>
                  <BotsSummary playtest={playtest} />
                </Part>
              )}
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

function PlanDrawing({
  layout,
  check,
  killZones,
  zonesShown,
  picked,
  onPick,
}: {
  layout: Layout;
  check: Check | null;
  killZones?: Playtest["kill_zones"];
  zonesShown: boolean;
  picked: number | null;
  onPick: (id: number) => void;
}) {
  return (
    <div className="flex flex-col gap-2">
      <Map2d
        layout={layout}
        rules={check?.rules}
        killZones={killZones}
        selected={picked}
        onSelect={onPick}
        overlay={<WalkerMarker size={layout.size_m} />}
      />
      <MapLegend
        killZones={zonesShown}
        fences={layout.covers.some((cover) => cover.fence)}
        rules={picked !== null && !!check?.rules.find((r) => r.id === picked)?.location?.length}
      />
    </div>
  );
}

// The card's re-test and this playtest are separate runs of the bots, so their numbers differ a little.
function FreshRun({ tested }: { tested: NonNullable<RunVersion["tested"]> }) {
  const shares = [tested.normal, tested.swapped].map((rate) => (rate === null ? "no decided rounds" : `${percent(rate)}%`));
  return (
    <p data-testid="fresh-run" className="text-xs text-muted-foreground">
      A fresh bot run on the approved map. The card you approved said {shares[0]} and, sides swapped, {shares[1]}; a new
      run moves the numbers a little.
    </p>
  );
}

// The two fairness bars and what they mean.
function BotsSummary({ playtest, tested }: { playtest: Playtest; tested?: RunVersion["tested"] }) {
  // Unfair overall: say which spawn's side it leans to, when the pooled share shows it.
  const lean = pooledLean(playtest.spawn_a_win_rate);
  const word = playtest.fair ? "fair" : lean ? `${lean} over both arrangements` : "not fair";
  const verdict = playtest.borderline ? `${word} (borderline)` : word;
  return (
    <section aria-label="Bots" className="flex flex-col gap-2.5 text-sm">
      <p className="font-semibold">
        Bots say: <span className={cn(word.includes(" over ") ? "ink-text" : "font-hand text-base font-bold", playtest.fair ? "text-ok" : "text-primary")}>{verdict}</span>
      </p>
      <FairnessBar label="Team A wins" rate={playtest.normal.a_win_rate} interval={playtest.normal.a_win_ci95} borderline={playtest.normal.borderline} />
      <FairnessBar label="Sides swapped" rate={playtest.swapped.a_win_rate} interval={playtest.swapped.a_win_ci95} borderline={playtest.swapped.borderline} />
      {tested && <FreshRun tested={tested} />}
      <p className="text-xs text-muted-foreground">
        50% is even; fair is 45-55% from both sides (rule 12). The grey band is where the true share likely sits
        after {playtest.rounds} rounds each way. A relative comparison, not a prediction about real players.
      </p>
    </section>
  );
}

/** The bots sheet: the playtest of the newest layout, or why it isn't there yet; nothing before the map. */
export function BotsPanel({ events, results }: { events: readonly RunEvent[]; results: RunResults }) {
  const { timeline, stage } = useStages(events);
  const { layout } = results;
  if (!layout.data || layoutProblem(layout.data.layout)) return null;
  const playtest = currentPlaytest(results.playtest.data, layout.data.versions);
  const playtestFailed = stage("playtest") === "failed" || (results.playtest.failed && !playtest);
  const outOfDate =
    !playtest &&
    !playtestFailed &&
    stageAfterLastFix(events, "playtest") &&
    stage("playtest") === "done" &&
    !results.playtest.loading &&
    !layout.loading;
  // Bots are on their way: from the first rule check on, until the newest playtest has finished.
  const botsComing =
    results.playtest.loading ||
    (!timeline.stoppedAs &&
      !timeline.error &&
      !timeline.finished &&
      stage("check") !== "not_started" &&
      !stageAfterLastFix(events, "playtest"));

  const tested = playtest ? layout.data.versions.find((v) => v.version === playtest.layout_version)?.tested : null;
  const body = playtest ? (
    <BotsSummary playtest={playtest} tested={tested} />
  ) : outOfDate && !layout.failed ? (
    <Problem
      title="Bot results are out of date"
      text="They were made for an earlier version of the map."
      onRetry={() => {
        layout.retry();
        results.playtest.retry();
      }}
    />
  ) : playtestFailed ? (
    <Problem
      title="Bot playtest failed"
      text="The bots could not test the map. It is shown without kill zones."
      onRetry={results.playtest.failed ? results.playtest.retry : undefined}
    />
  ) : botsComing && !layout.failed ? (
    <div className="flex flex-col gap-2" role="status">
      <p className="text-sm text-muted-foreground">Waiting for the bots…</p>
      <div className="h-7 border bg-[repeating-linear-gradient(135deg,var(--grid)_0_6px,transparent_6px_12px)]" />
    </div>
  ) : null;
  if (!body) return null;
  const version = layout.data.versions.length > 1 ? `map v${Math.max(...layout.data.versions.map((v) => v.version))} · ` : "";
  return (
    <Sheet title="Bots" label={null} meta={playtest ? `${version}${playtest.rounds} rounds` : undefined}>
      <div className="p-3.5">{body}</div>
    </Sheet>
  );
}
