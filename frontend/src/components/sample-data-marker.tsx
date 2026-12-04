import { FlaskConicalIcon } from "lucide-react";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import type { RunData } from "@/lib/use-run-data";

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
  if (!data) return null;
  return (
    <>
      {data.fix_rounds === "stub" && (
        <Badge variant="destructive" title={SAMPLE_DATA}>
          Sample data
        </Badge>
      )}
      {data.model_mode === "replay" && <Badge variant="outline">Replayed model answers</Badge>}
    </>
  );
}
