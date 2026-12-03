"use client";

import { Minimize, Pause, Play } from "lucide-react";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from "react";
import { createPortal } from "react-dom";
import { Group, type Object3D } from "three";
import ThreeScene, { type ViewMode } from "@/components/three-scene";
import { useInkPalette } from "@/components/three-viewer";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Toggle } from "@/components/ui/toggle";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { KillZones, RoundFrames, RoundPick, SpawnSide } from "@/lib/api";
import { buildInkModel, buildKillZones, disposeModel, type InkPalette } from "@/lib/ink-model";
import type { Layout } from "@/lib/layout";
import { buildRoundOverlay } from "@/lib/round-overlay";
import {
  SPEEDS,
  botNames,
  duration,
  formatTime,
  killTicks,
  logUpTo,
  outcomeLine,
  pickLabel,
  roundLog,
  seedOf,
  seek,
  snapshotAt,
  start,
  step,
  toggle,
  type PlayerState,
  type Speed,
} from "@/lib/round-player";
import { useWatchRound } from "@/lib/use-watch-round";
import { cn } from "@/lib/utils";

const CHIP = "rounded-sm border border-foreground bg-card text-foreground shadow-sheet-sm";
const SHEET = "border border-foreground bg-card text-card-foreground shadow-sheet";
const VIEWS: ViewMode[] = ["orbit", "top"];
const NO_LOCK = { current: null };

/** The round's clock: it runs while playing, on animation frames. */
function useClock(round: RoundFrames) {
  const [state, setState] = useState<PlayerState>(start);
  const playing = state.playing;
  useEffect(() => {
    if (!playing) return;
    let last = performance.now();
    let frame = requestAnimationFrame(function tick(now) {
      const ms = Math.min(Math.max(now - last, 0), 100); // a hidden tab doesn't jump ahead
      last = now;
      setState((was) => step(was, round, ms));
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  }, [playing, round]);
  return {
    state,
    toggle: () => setState((was) => toggle(was, round)),
    seek: (t: number) => setState((was) => seek(was, round, t)),
    speed: (speed: Speed) => setState((was) => ({ ...was, speed })),
  };
}

function Name({ side, children, palette }: { side: SpawnSide | null; children: string; palette: InkPalette }) {
  return (
    <span className="font-medium" style={side ? { color: side === "spawn_a" ? palette.spawnA : palette.spawnB } : undefined}>
      {children}
    </span>
  );
}

/** The round on the model, with its clock, timeline, log and speeds. Keyed by round, so each starts at 0. */
function Round({
  round,
  ink,
  palette,
  view,
  zones,
  picks,
  picked,
  onPick,
}: {
  round: RoundFrames;
  ink: ReturnType<typeof buildInkModel>;
  palette: InkPalette;
  view: ViewMode;
  /** Kill zones to draw under the bots, or null. */
  zones: Object3D | null;
  picks: RoundPick[];
  picked: string;
  onPick: (id: string) => void;
}) {
  const overlay = useMemo(() => buildRoundOverlay(round, palette), [round, palette]);
  useEffect(() => () => disposeModel(overlay.group), [overlay]);
  // One stable object for the scene: the bots, and the zones when they are on.
  const stage = useMemo(() => new Group(), []);
  useLayoutEffect(() => {
    stage.add(overlay.group);
    if (zones) stage.add(zones);
    return () => {
      stage.remove(overlay.group);
      if (zones) stage.remove(zones);
    };
  }, [stage, overlay, zones]);
  const clock = useClock(round);
  const { t, playing, speed } = clock.state;
  // Before the scene's effects: the frame it asks for must see the bots where they are now.
  useLayoutEffect(() => overlay.update(t), [overlay, t]);

  const end = duration(round);
  const ended = t >= end;
  const log = useMemo(() => roundLog(round), [round]);
  const shown = logUpTo(log, t);
  const ticks = useMemo(() => killTicks(round), [round]);
  const names = useMemo(() => botNames(round), [round]);
  const now = snapshotAt(round, t);
  const left = { spawn_a: 0, spawn_b: 0 };
  round.bots.forEach((bot, i) => now.alive[i] && left[bot.side]++);
  const feed = useRef<HTMLOListElement>(null);
  const play = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    // A round that arrives with focus still on the layer (or lost with the chip that was pressed) gets it on Play.
    const at = document.activeElement;
    if (!at || at === document.body || at === play.current?.closest("[role=dialog]")) play.current?.focus();
  }, []);
  useEffect(() => {
    feed.current?.scrollTo?.({ top: feed.current.scrollHeight });
  }, [shown.length]);

  return (
    <>
      <div className="absolute inset-0">
        <ThreeScene model={ink} overlay={stage} sky={null} mode={view} redraw={Math.round(t * 1000) * 2 + (zones ? 1 : 0)} onLockChange={() => {}} lockRef={NO_LOCK} />
      </div>

      <section aria-label="Round so far" className={cn(SHEET, "pointer-events-auto absolute right-3 top-14 z-10 flex max-h-[40%] w-72 max-w-[calc(100%-1.5rem)] flex-col gap-1 p-3 text-sm")}>
        <h3 className="font-semibold">This round</h3>
        <ol ref={feed} className="flex flex-col gap-1 overflow-y-auto" aria-live="off">
          {shown.length === 0 && <li className="text-muted-foreground">The bots are on their way.</li>}
          {shown.map((line, i) => (
            <li key={i} className={cn("flex gap-2", i === shown.length - 1 && "font-medium")}>
              <span className="w-9 shrink-0 text-muted-foreground tabular-nums">{formatTime(line.t)}</span>
              <span>
                {line.kind === "end" ? (
                  line.text
                ) : (
                  <LineText text={line.text} names={names} round={round} palette={palette} />
                )}
              </span>
            </li>
          ))}
        </ol>
      </section>

      <section aria-label="Replay controls" className={cn(SHEET, "absolute inset-x-3 bottom-3 z-10 mx-auto flex max-w-4xl flex-col gap-2 p-3")}>
        <div className="flex items-center gap-3">
          <Button ref={play} size="icon-sm" variant="outline" aria-label={playing ? "Pause" : ended ? "Play again" : "Play"} onClick={clock.toggle}>
            {playing ? <Pause /> : <Play />}
          </Button>
          <div className="relative h-6 grow rounded-sm has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-solid has-[:focus-visible]:outline-ring">
            <div className="absolute inset-x-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-muted" />
            <div className="absolute left-0 top-1/2 h-1 -translate-y-1/2 rounded-full bg-primary" style={{ width: `${end ? (t / end) * 100 : 0}%` }} />
            {ticks.map((tick, i) => (
              <span
                key={i}
                data-kill={tick.side}
                className="pointer-events-none absolute top-0 h-2 w-0.5 -translate-x-1/2 rounded-full"
                style={{ left: `${tick.share * 100}%`, background: tick.side === "spawn_a" ? palette.spawnA : palette.spawnB }}
              />
            ))}
            <input
              type="range"
              aria-label="Round time"
              aria-valuetext={`${formatTime(t)} of ${formatTime(end)}`}
              className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
              min={0}
              max={end}
              step={0.05}
              value={t}
              onChange={(e) => clock.seek(Number(e.target.value))}
            />
          </div>
          <span className="shrink-0 text-sm tabular-nums">
            {formatTime(t)} / {formatTime(end)}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ToggleGroup variant="outline" size="sm" spacing={1} aria-label="Round" value={[picked]} onValueChange={(v) => v[0] && onPick(v[0])} className="flex-wrap">
            {picks.map((pick) => (
              <ToggleGroupItem key={pick.id} value={pick.id}>
                {pickLabel(pick)}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <span className="grow text-sm" aria-live="polite">
            {ended ? outcomeLine(round) : `A has ${left.spawn_a} bots, B has ${left.spawn_b}`}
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
    </>
  );
}

/** A log sentence with each bot's name in its side's colour. */
function LineText({ text, names, round, palette }: { text: string; names: string[]; round: RoundFrames; palette: InkPalette }) {
  const side = new Map(names.map((name, i) => [name, round.bots[i].side]));
  return (
    <>
      {text.split(/\b([AB][1-5])\b/).map((part, i) =>
        side.has(part) ? (
          <Name key={i} side={side.get(part)!} palette={palette}>
            {part}
          </Name>
        ) : (
          part
        ),
      )}
    </>
  );
}

/** Watching a round: fullscreen over the page, the ink model with the bots moving on it. */
export default function WatchPlayer({
  runId,
  layout,
  layoutVersion,
  killZones,
  returnFocus,
  onClose,
}: {
  runId: string;
  layout: Layout;
  layoutVersion: number;
  killZones: KillZones | null;
  /** Gets focus back when the player closes. */
  returnFocus: RefObject<HTMLElement | null>;
  onClose: () => void;
}) {
  const root = useRef<HTMLDivElement>(null);
  const palette = useInkPalette();
  const ink = useMemo(() => buildInkModel(layout, palette), [layout, palette]);
  useEffect(() => () => disposeModel(ink), [ink]);
  const [view, setView] = useState<ViewMode>("orbit");
  const [showZones, setShowZones] = useState(false);
  const zones = useMemo(() => (killZones ? buildKillZones(killZones, layout.size_m, palette.zone) : null), [killZones, layout, palette.zone]);
  useEffect(
    () => () => {
      if (zones) disposeModel(zones);
    },
    [zones],
  );
  const watch = useWatchRound(runId);

  useEffect(() => {
    const element = root.current;
    if (!element) return;
    let entered = false;
    // Esc leaves fullscreen without a keypress we could see, so follow the browser.
    const follow = () => {
      if (document.fullscreenElement === element) entered = true;
      else if (entered) onClose();
    };
    // In the capture phase and stopped there: the panel this layer opened from must not also see the Esc.
    const key = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      onClose();
    };
    // The page behind is out of reach for keys, pointer and screen readers while this layer is open.
    const behind = [...document.body.children].filter((node) => node !== element && !node.hasAttribute("inert"));
    behind.forEach((node) => node.setAttribute("inert", ""));
    document.addEventListener("fullscreenchange", follow);
    window.addEventListener("keydown", key, true);
    element.focus();
    // Refused (no support, or not from a click): the layer still fills the page.
    element.requestFullscreen?.()?.catch(() => {});
    const back = returnFocus.current;
    return () => {
      document.removeEventListener("fullscreenchange", follow);
      window.removeEventListener("keydown", key, true);
      behind.forEach((node) => node.removeAttribute("inert"));
      if (document.fullscreenElement === element) document.exitFullscreen?.()?.catch(() => {});
      back?.focus();
    };
  }, [onClose, returnFocus]);

  const note = watch.failure
    ? watch.failure === "rounds"
      ? "The rounds couldn't be loaded."
      : "This round couldn't be loaded."
    : watch.empty
      ? "The bots drew every round they played here, so there is nothing to watch."
      : null;

  return createPortal(
    <div ref={root} role="dialog" aria-modal="true" aria-label="Watch a round" tabIndex={-1} className="fixed inset-0 z-50 overflow-hidden bg-background bg-graph">
      {watch.round && watch.rounds && watch.picked && (
        <Round key={watch.round.id} round={watch.round} ink={ink} palette={palette} view={view} zones={showZones ? zones : null} picks={watch.rounds.rounds} picked={watch.picked} onPick={watch.pick} />
      )}

      <div className="pointer-events-none absolute inset-x-3 top-3 z-20 flex flex-wrap items-center gap-2 [&>*]:pointer-events-auto">
        <h2 className={cn(CHIP, "px-2 py-1 text-sm font-semibold")}>
          Watch a round
          {watch.picked && <small className="ml-2 font-normal text-muted-foreground">{seedOf(watch.picked).toLowerCase()} · map v{layoutVersion}</small>}
        </h2>
        <ToggleGroup variant="outline" size="sm" spacing={0} aria-label="Camera" className="bg-card shadow-sheet-sm" value={[view]} onValueChange={(v) => v[0] && setView(v[0] as ViewMode)}>
          {VIEWS.map((mode) => (
            <ToggleGroupItem key={mode} value={mode}>
              {mode === "orbit" ? "Orbit" : "Top"}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        {zones && (
          <Toggle variant="outline" size="sm" className="bg-card shadow-sheet-sm" pressed={showZones} onPressedChange={setShowZones}>
            Kill zones
          </Toggle>
        )}
        <Button size="sm" variant="outline" className="ml-auto shadow-sheet-sm" onClick={onClose}>
          <Minimize data-icon="inline-start" />
          Exit fullscreen
        </Button>
      </div>

      {(watch.loading || note) && (
        <div className="absolute inset-x-0 top-1/3 z-20 flex justify-center px-4">
          <div className={cn(SHEET, "flex w-full max-w-sm flex-col gap-2 p-3 text-sm")} role={note ? "alert" : "status"}>
            {note ? (
              <>
                <p>{note}</p>
                {watch.failure && (
                  <Button size="sm" variant="outline" className="self-start" onClick={watch.retry}>
                    Try again
                  </Button>
                )}
              </>
            ) : (
              <Progress value={null}>
                <span className="font-medium">The bots are playing the round…</span>
              </Progress>
            )}
          </div>
        </div>
      )}
    </div>,
    document.body,
  );
}
