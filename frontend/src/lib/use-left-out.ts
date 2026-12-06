"use client";

import { useEffect, useState } from "react";
import { createApi, type LeftOutInk } from "@/lib/api";

/** The ink the reader left off the run's map; empty while it loads and when the request fails. */
export function useLeftOut(runId: string, baseUrl?: string): LeftOutInk[] {
  const [loaded, setLoaded] = useState<{ key: string; ink: LeftOutInk[] } | null>(null);
  const key = `${baseUrl ?? ""}|${runId}`;

  useEffect(() => {
    let current = true;
    createApi({ baseUrl })
      .getLeftOut(runId)
      .then(
        (ink) => current && setLoaded({ key, ink }),
        () => {}, // nothing to show is the same as nothing left out
      );
    return () => {
      current = false;
    };
  }, [runId, baseUrl, key]);

  return loaded?.key === key ? loaded.ink : [];
}
