"use client";

import { useState } from "react";
import { Map2d, MapLegend } from "@/components/map-2d";
import { Badge } from "@/components/ui/badge";
import { rateText } from "@/lib/map-2d";
import type { ShowcaseBundle } from "@/lib/showcase/bundle";

/** One saved run's final map in 2D, marked as recorded so nothing reads as a live model call. */
export function RecordedRun({ bundle }: { bundle: ShowcaseBundle }) {
  const [selected, setSelected] = useState<number | null>(null);
  const step = bundle.steps[bundle.steps.length - 1];
  const rules = step.check?.rules ?? [];
  const failed = rules.filter((rule) => !rule.passed).length;
  const playtest = step.playtest;
  return (
    <section aria-labelledby="recorded-run-title" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="outline">Recorded run</Badge>
        <h2 id="recorded-run-title" className="font-heading text-xl font-semibold">
          {bundle.title}
        </h2>
        <span className="text-sm text-muted-foreground">saved {bundle.recorded}</span>
      </div>
      <p className="text-sm text-muted-foreground">{bundle.source}</p>
      <Map2d
        layout={step.layout}
        rules={rules}
        killZones={playtest?.kill_zones}
        selected={selected}
        onSelect={(id) => setSelected((on) => (on === id ? null : id))}
      />
      <MapLegend killZones={!!playtest} rules={rules.length > 0} />
      <ul className="text-sm">
        {step.check && (
          <li>
            Rules: {rules.length - failed} of {rules.length} hold
          </li>
        )}
        {playtest && <li>Spawn A wins {rateText(playtest.spawn_a_win_rate, playtest.spawn_a_win_ci95)} of the bot rounds</li>}
      </ul>
    </section>
  );
}
