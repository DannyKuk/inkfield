import { FlaskConicalIcon } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import type { Run } from "@/lib/api";

export type RunData = Pick<Run, "fix_rounds" | "model_mode">;

export const SAMPLE_DATA = "Sample data: these fix cards are not checked against your map";

/** Red, in every stub round's dialog: the cards come from a fixture. */
export function SampleDataAlert({ className }: { className?: string }) {
  return (
    <Alert variant="destructive" className={className}>
      <FlaskConicalIcon aria-hidden />
      <AlertDescription className="font-medium text-foreground">{SAMPLE_DATA}</AlertDescription>
    </Alert>
  );
}

/** In the run header: red for stub fix rounds, a quiet note for replayed model answers, nothing for a real run. */
export function RunDataNotice({ data }: { data: RunData | null }) {
  if (!data) return null; // not loaded, or a run from before the modes were kept
  return (
    <>
      {data.fix_rounds === "stub" && (
        <Badge variant="destructive" className="h-auto whitespace-normal text-center">
          {SAMPLE_DATA}
        </Badge>
      )}
      {data.model_mode === "replay" && <Badge variant="outline">Replayed model answers</Badge>}
    </>
  );
}

/** In the run header of the public demo: this run is saved and cannot be changed. */
export function DemoNotice() {
  return <Badge variant="secondary">Demo: a saved run, read-only</Badge>;
}
