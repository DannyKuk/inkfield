"use client";

import { createContext } from "react";

/** On a demo question: the answer the saved run gave, and whether every choice has its own path. */
export interface DemoChoice {
  prepared: string;
  /** The answers the demo can follow: every saved path's choice in fix round 1, else the saved one. */
  choices: string[];
  /** Fix round 1: each choice leads to its own saved path. */
  branch: boolean;
}

export const DemoChoiceContext = createContext<DemoChoice | null>(null);

/** The line on a choice the demo can't follow. */
export function otherAnswerNote(prepared: string): string {
  return `In the full app this changes the map. The demo goes on with “${prepared}”.`;
}

export const OTHER_CHOICE = "In the full app you could choose here too.";
