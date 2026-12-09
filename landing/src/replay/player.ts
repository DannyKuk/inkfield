// Steps through the replay on a timer: waits at the visitor's card, and while off screen or paused.
import type { Replay } from "./data.ts";
import { beatsFor, type Beat, type ChoiceId } from "./steps.ts";

export interface Clock {
  set(run: () => void, ms: number): unknown;
  clear(handle: unknown): void;
}

export const realClock: Clock = {
  set: (run, ms) => setTimeout(run, ms),
  clear: (handle) => clearTimeout(handle as ReturnType<typeof setTimeout>),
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
  dispose(): void;
}

export function createPlayer(replay: Replay, onChange: (state: PlayerState) => void, clock: Clock = realClock): Player {
  let choice: ChoiceId | null = null;
  let beats = beatsFor(replay, null);
  let index = 0;
  let paused = false;
  let visible = false;
  let timer: unknown = null;

  const state = (): PlayerState => ({
    beats,
    index,
    beat: beats[index],
    choice,
    paused,
    done: choice !== null && index === beats.length - 1,
  });
  const stop = () => {
    if (timer !== null) clock.clear(timer);
    timer = null;
  };
  const canAdvance = () => !beats[index].stop && index < beats.length - 1;
  const schedule = () => {
    stop();
    if (visible && !paused && canAdvance())
      timer = clock.set(() => {
        timer = null;
        advance();
      }, beats[index].ms);
  };
  const show = () => {
    schedule();
    onChange(state());
  };
  function advance() {
    if (!canAdvance()) return;
    index += 1;
    show();
  }

  return {
    state,
    setVisible(next) {
      if (next === visible) return;
      visible = next;
      schedule();
    },
    setPaused(next) {
      paused = next;
      show();
    },
    next: advance,
    choose(next) {
      if (!beats[index].stop || choice) return;
      choice = next;
      beats = beatsFor(replay, next);
      index += 1;
      show();
    },
    again() {
      choice = null;
      beats = beatsFor(replay, null);
      index = 0;
      paused = false;
      show();
    },
    dispose: stop,
  };
}
