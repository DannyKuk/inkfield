"use client";

import { useEffect, useState } from "react";

/** Whether the picture at `url` loads: `none` for no url or a failed load (a run with no photo is a 404). */
export function usePhoto(url: string | undefined): "loading" | "ready" | "none" {
  const [result, setResult] = useState<{ url: string; ok: boolean } | null>(null);

  useEffect(() => {
    if (!url) return;
    const image = new Image();
    let current = true;
    image.onload = () => current && setResult({ url, ok: true });
    image.onerror = () => current && setResult({ url, ok: false });
    image.src = url;
    return () => {
      current = false;
      image.onload = image.onerror = null;
    };
  }, [url]);

  if (!url) return "none";
  if (result?.url !== url) return "loading";
  return result.ok ? "ready" : "none";
}
