"use client";

import { useMemo } from "react";
import { EditorPreview } from "@/components/editor-preview-lazy";
import { MapEditor } from "@/components/map-editor";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { createApi, type RunEvent } from "@/lib/api";
import { newestVersion } from "@/lib/map-2d";
import { useLeftOut } from "@/lib/use-left-out";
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
  const leftOut = useLeftOut(runId, baseUrl);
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
        leftOut={leftOut}
        onCancel={onClose}
        restart={!!timeline.error || !!timeline.stoppedAs}
        lockReason={saveLock}
        fill
        statusNote={`editing map v${baseVersion}`}
        preview={(draft) => <EditorPreview draft={draft} />}
        onSave={async (edited) => {
          await api.saveLayout(runId, edited, baseVersion);
          onClose();
          onSaved?.();
        }}
      />
    </div>
  );
}
