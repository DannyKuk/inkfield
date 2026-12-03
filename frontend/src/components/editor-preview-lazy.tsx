"use client";

import dynamic from "next/dynamic";
import { Sheet } from "@/components/sheet";

// three.js and the palette need the browser, so the preview is never rendered on the server.
export const EditorPreview = dynamic(() => import("@/components/editor-preview").then((m) => m.EditorPreview), {
  ssr: false,
  loading: () => <Sheet title="3D preview" meta="live" label="3D preview" className="shadow-sheet" />,
});
