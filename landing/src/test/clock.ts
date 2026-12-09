// A clock the test moves by hand.
import type { Clock } from "../replay/player.ts";

export function fakeClock() {
  let now = 0;
  const due = new Map<number, { at: number; run: () => void }>();
  let next = 1;
  const clock: Clock = {
    set: (run, ms) => {
      due.set(next, { at: now + ms, run });
      return next++;
    },
    clear: (handle) => void due.delete(handle as number),
    now: () => now,
  };
  const tick = (ms: number) => {
    const end = now + ms;
    for (;;) {
      const [id, first] = [...due.entries()].sort((a, b) => a[1].at - b[1].at)[0] ?? [];
      if (!first || first.at > end) break;
      due.delete(id!);
      now = first.at;
      first.run();
    }
    now = end;
  };
  return { clock, tick, pending: () => due.size };
}
