"use client";

import { useMemo } from "react";
import { MapEditor } from "@/components/map-editor";
import { Sheet } from "@/components/sheet";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { createApi, type RunEvent } from "@/lib/api";
import { newestVersion } from "@/lib/map-2d";
import { deriveTimeline } from "@/lib/run-stages";
import type { RunResults } from "@/lib/use-run-results";

const RUNNING = "Save once the run has finished or stopped";
const STALE = "The map changed since you opened the editor";

/** The editor in place of the whole run view, opened on layout version `baseVersion`. */
export function EditTakeover({
  runId,
  events,
  results,
  baseVersion,
  baseUrl,
  lockReason,
  onClose,
  onSaved,
}: {
  runId: string;
  events: readonly RunEvent[];
  results: RunResults;
  /** The layout version the editor opened on; edits are saved against it. */
  baseVersion: number;
  baseUrl?: string;
  /** Why saving is off now (an approval or a question waits); null or missing when it can. */
  lockReason?: string | null;
  onClose: () => void;
  /** Called after an edit was saved and the run went on, so the event stream can be opened again. */
  onSaved?: () => void;
}) {
  const timeline = useMemo(() => deriveTimeline(events), [events]);
  const data = results.layout.data;
  if (!data) return null;
  const api = createApi({ baseUrl });
  const newest = newestVersion(data.versions);
  // A newer version (an applied fix) means these edits can never be saved; the user reopens on it instead.
  const stale = newest !== null && newest > baseVersion;
  const running = !timeline.finished && !timeline.error && !timeline.stoppedAs;
  const saveLock = stale ? STALE : (lockReason ?? (running ? RUNNING : null));
  return (
    <div className="flex min-h-0 w-full flex-1 flex-col gap-3">
      {stale && (
        <Alert>
          <AlertTitle>{STALE}</AlertTitle>
          <AlertDescription>
            A fix was applied, so these edits can&apos;t be saved on it. They stay here for you to look at. To edit
            the new map, press Cancel, then Edit map.
          </AlertDescription>
        </Alert>
      )}
      <MapEditor
        layout={data.layout}
        baseUrl={baseUrl}
        photoUrl={api.sketchUrl(runId)}
        onCancel={onClose}
        restart={!!timeline.error || !!timeline.stoppedAs}
        lockReason={saveLock}
        fill
        statusNote={`editing map v${baseVersion}`}
        preview={<PreviewSlot />}
        onSave={async (edited) => {
          await api.saveLayout(runId, edited, baseVersion);
          onClose();
          onSaved?.();
        }}
      />
    </div>
  );
}

// The live 3D preview of the edits goes here; until it exists the spot says so.
function PreviewSlot() {
  return (
    <Sheet title="3D preview" meta="coming soon" label="3D preview" className="shadow-sheet">
      <p className="p-3.5 text-sm text-muted-foreground">
        A live 3D view of your edits will show here. The model of the saved map comes back when you leave the editor.
      </p>
    </Sheet>
  );
}
