"use client";

import { Pause, Play, SkipForward } from "lucide-react";
import { useLayoutEffect, useMemo } from "react";
import type { Object3D } from "three";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { RoundFrames, RoundPick } from "@/lib/api";
import { disposeModel, type InkPalette } from "@/lib/ink-model";
import { buildRoundFigures } from "@/lib/round-figures";
import { SPEEDS, duration, formatTime, outcomeLine, pickLabel, snapshotAt, type Speed } from "@/lib/round-player";
import { useInkPalette } from "@/lib/use-ink-palette";
import { useRoundClock } from "@/lib/use-round-clock";
import { useWatchRound } from "@/lib/use-watch-round";
import { cn } from "@/lib/utils";

const SHEET = "pointer-events-auto w-full max-w-xl border border-foreground bg-card p-2.5 text-sm text-card-foreground shadow-sheet";

/** One round on the scene, with its clock. Keyed by round, so each starts at 0 and plays at once. */
function BotsRound({
  round,
  palette,
  pick,
  place,
  layoutVersion,
  onNext,
  onFigures,
  onLive,
  onRedraw,
}: {
  round: RoundFrames;
  palette: InkPalette;
  pick: RoundPick | undefined;
  /** "2 of 4". */
  place: string;
  layoutVersion: number;
  onNext: (() => void) | null;
  onFigures: (figures: Object3D | null) => void;
  onLive: (live: boolean) => void;
  onRedraw: () => void;
}) {
  const figures = useMemo(() => buildRoundFigures(round, palette), [round, palette]);
  const clock = useRoundClock(round);
  const { t, playing, speed } = clock.state;
  // Before the scene draws: the figures stand where the clock says.
  useLayoutEffect(() => {
    figures.update(t);
    if (!playing) onRedraw(); // a seek or the stop of the clock; while playing the scene draws every frame
  }, [figures, t, playing, onRedraw]);
  useLayoutEffect(() => {
    onFigures(figures.group);
    return () => {
      onFigures(null);
      disposeModel(figures.group);
    };
  }, [figures, onFigures]);
  useLayoutEffect(() => {
    onLive(playing);
    return () => onLive(false);
  }, [playing, onLive]);

  const end = duration(round);
  const ended = t >= end;
  const now = snapshotAt(round, t);
  const left = { spawn_a: 0, spawn_b: 0 };
  round.bots.forEach((bot, i) => now.alive[i] && left[bot.side]++);

  return (
    <section aria-label="Bots playing" className={cn(SHEET, "flex flex-col gap-2")}>
      <div className="flex items-center gap-2">
        <Button size="icon-sm" variant="outline" aria-label={playing ? "Pause" : ended ? "Play again" : "Play"} onClick={clock.toggle}>
          {playing ? <Pause /> : <Play />}
        </Button>
        <input
          type="range"
          aria-label="Round time"
          aria-valuetext={`${formatTime(t)} of ${formatTime(end)}`}
          className="h-6 min-w-0 grow cursor-pointer accent-primary"
          min={0}
          max={end}
          step={0.05}
          value={t}
          onChange={(e) => clock.seek(Number(e.target.value))}
        />
        <span className="shrink-0 tabular-nums">
          {formatTime(t)} / {formatTime(end)}
        </span>
        <Button size="sm" variant="outline" disabled={!onNext} onClick={onNext ?? undefined}>
          <SkipForward data-icon="inline-start" />
          Next round
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span>
          <span className="font-medium">{pick ? pickLabel(pick) : round.id}</span>
          <span className="ml-2 text-muted-foreground">
            {place} · map v{layoutVersion}
          </span>
        </span>
        <span className="grow" aria-live="polite">
          {ended ? (
            outcomeLine(round)
          ) : (
            <>
              <span style={{ color: palette.spawnA }}>A</span> has {left.spawn_a}, <span style={{ color: palette.spawnB }}>B</span> has {left.spawn_b}
            </>
          )}
        </span>
        <ToggleGroup variant="outline" size="sm" spacing={0} aria-label="Speed" value={[String(speed)]} onValueChange={(v) => v[0] && clock.speed(Number(v[0]) as Speed)}>
          {SPEEDS.map((s) => (
            <ToggleGroupItem key={s} value={String(s)} aria-label={`${s} times speed`}>
              {s === 0.5 ? "½×" : `${s}×`}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>
    </section>
  );
}

/** The bots playing the finished map, one recorded round at a time, as figures on whichever model is shown. */
export function SceneBots({
  runId,
  layoutVersion,
  onFigures,
  onLive,
  onRedraw,
}: {
  runId: string;
  /** The map version on screen; rounds of any other version are not shown on it. */
  layoutVersion: number;
  onFigures: (figures: Object3D | null) => void;
  /** True while the round plays, so the scene draws every frame. */
  onLive: (live: boolean) => void;
  /** Asks for one more draw, when the figures moved while paused. */
  onRedraw: () => void;
}) {
  const palette = useInkPalette();
  const watch = useWatchRound(runId);
  const picks = watch.rounds?.rounds ?? [];
  const at = picks.findIndex((p) => p.id === watch.picked);
  const next = picks.length > 1 ? () => watch.pick(picks[(at + 1) % picks.length].id) : null;
  const stale = !!watch.rounds && watch.rounds.layout_version !== layoutVersion;

  if (watch.round && !stale) {
    return (
      <BotsRound
        key={watch.round.id}
        round={watch.round}
        palette={palette}
        pick={picks[at]}
        place={`${at + 1} of ${picks.length}`}
        layoutVersion={layoutVersion}
        onNext={next}
        onFigures={onFigures}
        onLive={onLive}
        onRedraw={onRedraw}
      />
    );
  }

  const note = stale
    ? "The bots played an earlier version of the map, so their rounds don't fit this one."
    : watch.failure === "rounds"
      ? "The rounds couldn't be loaded."
      : watch.failure
        ? "This round couldn't be loaded."
        : watch.empty
          ? "The bots drew every round they played here, so there is nothing to watch."
          : null;
  return (
    <div className={SHEET} role={note ? "alert" : "status"}>
      {note ? (
        <div className="flex flex-wrap items-center gap-2">
          <p className="grow">{note}</p>
          {watch.failure && (
            <Button size="sm" variant="outline" onClick={watch.retry}>
              Try again
            </Button>
          )}
          {watch.failure === "frames" && next && (
            <Button size="sm" variant="outline" onClick={next}>
              <SkipForward data-icon="inline-start" />
              Next round
            </Button>
          )}
        </div>
      ) : (
        <Progress value={null}>
          <span className="font-medium">The bots are playing the round…</span>
        </Progress>
      )}
    </div>
  );
}
