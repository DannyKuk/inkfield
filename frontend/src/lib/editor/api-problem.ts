import { ApiError } from "@/lib/api";

/** What the backend's list caps are called in its messages, and in words for the user. */
const COUNTED: Record<string, string> = {
  walls: "walls",
  covers: "covers",
  "points in a cover": "corners on one cover",
  "cover points in all": "cover corners in all",
  "outside points": "points marked as outside",
};

/** The server is too busy to check the map right now (503); asking again shortly is fine. */
export function isBusy(error: unknown): boolean {
  return error instanceof ApiError && error.status === 503 && error.code === "busy";
}

/** The limit a map is over, and what to do about it; each is a sentence. */
export interface TooBig {
  problem: string;
  fix: string;
}

/** Which size limit the map is over; null when the error is not about size. */
export function tooBigText(error: unknown): TooBig | null {
  if (!(error instanceof ApiError)) return null;
  if (error.status === 413) {
    return { problem: "The map is too big to send (over 1 MB).", fix: "Remove some walls or covers." };
  }
  if (error.status !== 422 || error.code !== "validation_error") return null;
  for (const { loc, message } of error.details ?? []) {
    const count = /at most (\d+) (.+?); this has (\d+)/.exec(message);
    if (count) {
      const what = COUNTED[count[2]] ?? count[2];
      return { problem: `The map has ${count[3]} ${what}, and a map can have at most ${count[1]}.`, fix: "Remove some." };
    }
    const side = /less than or equal to (\d+)/.exec(message);
    if (side && loc.includes("size_m")) {
      return { problem: `A map can be at most ${side[1]} m wide and ${side[1]} m deep.`, fix: "Make the map smaller." };
    }
  }
  return null;
}
