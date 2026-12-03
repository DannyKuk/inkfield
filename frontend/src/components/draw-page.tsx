"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { MapEditor } from "@/components/map-editor";
import { SiteHeader } from "@/components/site-header";
import { createApi } from "@/lib/api";
import { blankDraft } from "@/lib/editor";

/** The editor on a blank map with no run; the first Save starts one from the drawing. */
export function DrawPage() {
  const router = useRouter();
  const [blank] = useState(blankDraft);
  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader />
      <main className="mx-auto flex w-full max-w-screen-2xl flex-1 flex-col gap-4 p-4 sm:px-6">
        <MapEditor
          layout={blank}
          saveLabel="Save"
          fill
          statusNote="new map · not saved"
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
