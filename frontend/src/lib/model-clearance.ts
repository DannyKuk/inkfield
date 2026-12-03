"use client";

import { createContext, useContext, useEffect } from "react";

/** How far down the model's controls reach on each side (px from its top); the sheets start below. */
export type Clearance = { left: number; right: number };

export const NO_CLEARANCE: Clearance = { left: 0, right: 0 };

export const ClearanceContext = createContext<(clearance: Clearance) => void>(() => {});

/** The model tells the shell where its toolbar and notes list end, so the floating sheets never cover them. */
export function useReportClearance(left: number, right: number) {
  const report = useContext(ClearanceContext);
  useEffect(() => {
    report({ left, right });
    return () => report(NO_CLEARANCE);
  }, [report, left, right]);
}
