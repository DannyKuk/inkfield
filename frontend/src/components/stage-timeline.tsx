import { Card } from "@/components/ui/card";

// Placeholder: #77 fills this with live stage status from the run events.
const STAGES = [
  { name: "Read", note: "Reads your sketch" },
  { name: "Check", note: "Checks the map rules" },
  { name: "Playtest", note: "Bots play the map" },
  { name: "Fix rounds", note: "Coming in M2" },
  { name: "Scene", note: "Builds the 3D map" },
];

export function StageTimeline() {
  return (
    <nav aria-label="Stages">
      <ol className="flex gap-3 overflow-x-auto p-0.5">
        {STAGES.map((stage, i) => (
          <li key={stage.name} className="min-w-36 flex-1">
            <Card size="sm" className="h-full gap-1 px-3">
              <p className="text-sm font-medium">
                <span className="text-muted-foreground">{i + 1}. </span>
                {stage.name}
              </p>
              <p className="text-xs text-muted-foreground">{stage.note}</p>
              <p className="text-xs text-muted-foreground">Not started</p>
            </Card>
          </li>
        ))}
      </ol>
    </nav>
  );
}
