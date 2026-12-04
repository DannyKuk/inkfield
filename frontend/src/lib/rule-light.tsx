"use client";

import { createContext, useContext, useState, type ReactNode } from "react";

type RuleLight = { lit: number | null; setLit: (id: number | null) => void };

const RuleLightContext = createContext<RuleLight | null>(null);

/** The rule the pointer or focus is on, in the Rules list or on a dot of the model; shared by both. */
export function RuleLightProvider({ children }: { children: ReactNode }) {
  const [lit, setLit] = useState<number | null>(null);
  return <RuleLightContext.Provider value={{ lit, setLit }}>{children}</RuleLightContext.Provider>;
}

/** The shared light, or one of its own where no provider stands. */
export function useRuleLight(): RuleLight {
  const shared = useContext(RuleLightContext);
  const [lit, setLit] = useState<number | null>(null);
  return shared ?? { lit, setLit };
}
