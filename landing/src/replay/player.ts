// Steps through the replay on a timer: waits at the visitor's card, and while off screen or paused.
import type { BotRound, Replay } from "./data.ts";
import { beatsFor, type Beat, type ChoiceId } from "./steps.ts";

export interface Clock {
  set(run: () => void, ms: number): unknown;
  clear(handle: unknown): void;
  /** Milliseconds, only ever rising. */
  now(): number;
}

export const realClock: Clock = {
  set: (run, ms) => setTimeout(run, ms),
  clear: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
  now: () => performance.now(),
};

export interface PlayerState {
  beats: Beat[];
  index: number;
  beat: Beat;
  choice: ChoiceId | null;
  /** Paused by the visitor. */
  paused: boolean;
  /** At the last step of the chosen path. */
  done: boolean;
}

export interface Player {
  state(): PlayerState;
  /** On screen or not: the timer only runs while the panel is seen. */
  setVisible(visible: boolean): void;
  setPaused(paused: boolean): void;
  next(): void;
  choose(choice: ChoiceId): void;
  again(): void;
  /** How long the current step has played, in ms, not counting time paused or off screen. */
  elapsed(): number;
  /** Seen and not paused: time in the step moves. */
  running(): boolean;
  dispose(): void;
}

/** `rounds`: the bot rounds to play at their steps, by file; a step without its round keeps its reading time. */
export function createPlayer(replay: Replay, onChange: (state: PlayerState) => void, clock: Clock = realClock, rounds: Record<string, BotRound> = {}): Player {
  let choice: ChoiceId | null = null;
  let beats = beatsFor(replay, null, rounds);
  let index = 0;
  let paused = false;
  let visible = false;
  let timer: unknown = null;
  let banked = 0;
  let since: number | null = null;

  const state = (): PlayerState => ({
    beats,
    index,
    beat: beats[index],
    choice,
    paused,
    done: choice !== null && index === beats.length - 1,
  });
  const running = () => visible && !paused;
  const elapsed = () => banked + (since === null ? 0 : clock.now() - since);
  const hold = () => {
    banked = elapsed();
    since = null;
  };
  const resume = () => {
    if (running() && since === null) since = clock.now();
  };
  const enter = () => {
    banked = 0;
    since = running() ? clock.now() : null;
  };
  const stop = () => {
    if (timer !== null) clock.clear(timer);
    timer = null;
  };
  const canAdvance = () => !beats[index].stop && index < beats.length - 1;
  const schedule = () => {
    stop();
    if (!running() || !canAdvance()) return;
    const beat = beats[index];
    // A round picks up where it stopped; a text step gives its full reading time again.
    const wait = beat.round ? Math.max(0, beat.ms - elapsed()) : beat.ms;
    timer = clock.set(() => {
      timer = null;
      advance();
    }, wait);
  };
  const show = () => {
    schedule();
    onChange(state());
  };
  function advance() {
    if (!canAdvance()) return;
    index += 1;
    enter();
    show();
  }

  return {
    state,
    setVisible(next) {
      if (next === visible) return;
      hold();
      visible = next;
      resume();
      schedule();
    },
    setPaused(next) {
      hold();
      paused = next;
      resume();
      show();
    },
    next: advance,
    choose(next) {
      if (!beats[index].stop || choice) return;
      choice = next;
      beats = beatsFor(replay, next, rounds);
      index += 1;
      enter();
      show();
    },
    again() {
      choice = null;
      beats = beatsFor(replay, null, rounds);
      index = 0;
      paused = false;
      enter();
      show();
    },
    elapsed,
    running,
    dispose: stop,
  };
}
