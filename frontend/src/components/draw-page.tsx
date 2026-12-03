"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { EditorPreview } from "@/components/editor-preview-lazy";
import { MapEditor } from "@/components/map-editor";
import { SiteHeader } from "@/components/site-header";
import { Button } from "@/components/ui/button";
import { createApi } from "@/lib/api";
import { blankDraft } from "@/lib/editor";
import type { Draft } from "@/lib/editor";

/** Four walls along the edge, so the Openings step only sees the sides the user opens. */
function outlinedBlank(): Draft {
  const blank = blankDraft();
  const [w, h] = blank.size_m;
  return {
    ...blank,
    walls: [
      { a: [0, 0], b: [w, 0] },
      { a: [w, 0], b: [w, h] },
      { a: [w, h], b: [0, h] },
      { a: [0, h], b: [0, 0] },
    ],
  };
}

/** The editor on a blank map with no run; the first Save starts one from the drawing. */
export function DrawPage() {
  const router = useRouter();
  const [blank] = useState(outlinedBlank);
  const cancel = useRef<(() => void) | null>(null);
  const [saving, setSaving] = useState(false);
  return (
    <div className="flex min-h-screen flex-col wide:h-dvh">
      <SiteHeader>
        <span className="hidden font-mono text-xs text-muted-foreground sm:inline">new map · not saved</span>
        <Button variant="ghost" size="sm" disabled={saving} onClick={() => cancel.current?.()}>
          Back to start
        </Button>
      </SiteHeader>
      <main className="mx-auto flex w-full max-w-screen-2xl flex-1 flex-col gap-4 px-4 pb-4 sm:px-6 wide:min-h-0 wide:overflow-y-auto">
        <MapEditor
          layout={blank}
          preview={(draft) => <EditorPreview draft={draft} />}
          saveLabel="Save"
          fill
          untouchedHint="The outline is already drawn: four walls, 80 × 60 m. Erase a side to leave it open."
          cancelRef={cancel}
          onSavingChange={setSaving}
          onCancel={() => router.push("/")}
          onSave={async (drawn) => {
            const run = await createApi().createRunFromLayout(drawn);
            router.push(`/runs/${encodeURIComponent(run.id)}`);
          }}
        />
      </main>
    </div>
  );
}
