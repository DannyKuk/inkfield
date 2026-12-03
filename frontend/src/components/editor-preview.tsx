"use client";

import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState } from "react";
import { Sheet } from "@/components/sheet";
import type { Draft } from "@/lib/editor";
import { buildInkModel, disposeModel } from "@/lib/ink-model";
import type { Layout } from "@/lib/layout";
import { layoutProblem } from "@/lib/map-2d";
import { useInkPalette } from "@/lib/use-ink-palette";
import { useWebgl } from "@/lib/webgl";

// three.js needs the browser, and the editor should open before it has loaded.
const ThreeScene = dynamic(() => import("@/components/three-scene"), { ssr: false });

export const PREVIEW_DELAY_MS = 150;
const NOTE = "A quick preview of your edits. The themed scene is built when you save.";

/** `value`, once it has stopped changing for `ms`; the first value shows at once. */
function useSettled<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

/** The 3D preview of the map being edited: the ink model of the draft, rebuilt a moment after each edit. */
export function EditorPreview({ draft, delayMs = PREVIEW_DELAY_MS }: { draft: Draft; delayMs?: number }) {
  const palette = useInkPalette();
  const webgl = useWebgl();
  const lockRef = useRef<(() => void) | null>(null);
  const settled = useSettled(draft, delayMs);
  // Markers may be missing while editing; the model just leaves those pads out.
  const model = useMemo(
    () => (layoutProblem(settled as Layout) ? null : buildInkModel(settled, palette)),
    [settled, palette],
  );
  useEffect(
    () => () => {
      if (model) disposeModel(model);
    },
    [model],
  );

  return (
    <Sheet title="3D preview" meta="live" label="3D preview" className="shadow-sheet">
      {/* Absolute box: the Canvas needs a parent with a definite size. */}
      <div data-testid="editor-preview" className="relative aspect-4/3 w-full overflow-hidden bg-background bg-graph">
        {model && webgl && (
          <div className="absolute inset-0">
            <ThreeScene model={model} sky={null} mode="orbit" onLockChange={() => {}} lockRef={lockRef} />
          </div>
        )}
        {!webgl && (
          <p role="note" className="absolute inset-0 flex items-center justify-center p-4 text-center text-sm text-muted-foreground">
            3D preview unavailable. Your browser may not support WebGL.
          </p>
        )}
      </div>
      <p className="border-t px-3.5 py-2 text-xs text-muted-foreground">{NOTE} Drag to orbit, scroll to zoom.</p>
    </Sheet>
  );
}
