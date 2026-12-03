"use client";

import { useCallback, useEffect, useState } from "react";
import { SRGBColorSpace, TextureLoader, type Texture } from "three";
import { readSketchPref, writeSketchPref } from "@/lib/sketch-floor";

/** The run's sketch photo as a texture; `none` while it loads, and for a run with no photo (a 404). */
export function useSketchTexture(url: string | undefined): Texture | null {
  const [loaded, setLoaded] = useState<{ url: string; texture: Texture } | null>(null);

  useEffect(() => {
    if (!url) return;
    let current = true;
    let made: Texture | null = null;
    new TextureLoader().load(
      url,
      (texture) => {
        texture.colorSpace = SRGBColorSpace;
        if (current) {
          made = texture;
          setLoaded({ url, texture });
        } else texture.dispose();
      },
      undefined,
      () => {}, // no photo, or it did not load: the toggle stays away
    );
    return () => {
      current = false;
      made?.dispose();
    };
  }, [url]);

  return loaded && loaded.url === url ? loaded.texture : null;
}

/** The sketch switch of one run, off until turned on and kept for that run in this browser. */
export function useSketchPref(runId: string): [boolean, (on: boolean) => void] {
  // The viewer never renders on the server, so storage can be read at once.
  const [saved, setSaved] = useState(() => ({ runId, on: readSketchPref(runId) }));
  const on = saved.runId === runId ? saved.on : readSketchPref(runId);
  const set = useCallback(
    (next: boolean) => {
      setSaved({ runId, on: next });
      writeSketchPref(runId, next);
    },
    [runId],
  );
  return [on, set];
}
