"use client";

import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { SiteHeader } from "@/components/site-header";
import { useWebgl } from "@/lib/webgl";
import { cn } from "@/lib/utils";

/**
 * The run view: the model fills the screen and the sheets float over it.
 * With a tray (fix rounds) the model shrinks and the tray docks under it; a takeover (the editor) replaces it all.
 * Without WebGL the plan takes the model's place. Below 1100 px everything stacks in reading order.
 */
export function AppShell({
  timeline,
  viewer,
  plan,
  bots,
  history,
  tray,
  takeover,
}: {
  /** The stage strip, top centre. */
  timeline: React.ReactNode;
  /** The 3D model; it fills the run view and is never mounted without WebGL. */
  viewer?: React.ReactNode;
  /** The plan and rules sheet, left. */
  plan?: React.ReactNode;
  /** The bots sheet, right. */
  bots?: React.ReactNode;
  /** Under the bots. */
  history?: React.ReactNode;
  /** Docked under the model while set; the model makes room for it. */
  tray?: React.ReactNode;
  /** Replaces everything under the stage strip while set; the rest stays mounted, hidden, so it comes back as it was. */
  takeover?: React.ReactNode;
}) {
  const webgl = useWebgl();
  const docked = !!tray;
  const away = !!takeover;
  const layout = away
    ? ""
    : docked
      ? webgl
        ? "wide:grid wide:grid-cols-[22rem_minmax(0,1fr)] wide:grid-rows-[auto_minmax(20rem,45vh)_auto_1fr] wide:[grid-template-areas:'stages_stages'_'plan_model'_'plan_tray'_'bots_tray']"
        : "wide:grid wide:grid-cols-[22rem_minmax(0,1fr)] wide:grid-rows-[auto_auto_1fr] wide:[grid-template-areas:'stages_stages'_'plan_tray'_'bots_tray']"
      : webgl
        ? "wide:grid wide:h-full wide:grid-cols-[minmax(17rem,22rem)_minmax(24rem,1fr)_minmax(16rem,20rem)] wide:grid-rows-[auto_minmax(0,1fr)] wide:overflow-hidden wide:[grid-template-areas:'stages_stages_stages'_'plan_._bots']"
        : "wide:grid wide:h-full wide:grid-cols-[minmax(0,1fr)_20rem] wide:grid-rows-[auto_minmax(0,1fr)] wide:[grid-template-areas:'stages_stages'_'plan_bots']";
  // Over the model a sheet only covers itself, so drags on the free space reach the model.
  const float = "relative z-10 pointer-events-none *:pointer-events-auto *:shrink-0";
  // Over the model the sheets start one control row down, so the model's toolbar stays clear of them.
  const fill = docked
    ? ""
    : webgl
      ? "wide:mt-12 wide:max-h-[calc(100%-3rem)] wide:overflow-y-auto"
      : "wide:max-h-full wide:overflow-y-auto";

  return (
    <div className="flex h-dvh flex-col">
      <SiteHeader>
        <Link href="/" className={buttonVariants({ variant: "outline" })}>
          New map
        </Link>
      </SiteHeader>

      <main
        data-layout={away ? "takeover" : docked ? "tray" : "model"}
        data-webgl={webgl ? "on" : "off"}
        className={cn("relative flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4 *:shrink-0 sm:px-5", layout)}
      >
        <section
          aria-label="Stage timeline"
          // z-20: the stage details open over the sheets
          className={cn(float, "z-20 flex flex-col items-center gap-3 wide:[grid-area:stages] wide:justify-self-center")}
        >
          {timeline}
        </section>

        {takeover}

        {/* Its own layer, below the stage strip: the model's controls never run under the strip or over the sheets. */}
        {webgl && (
          <div
            role="region"
            aria-label="3D model"
            hidden={away}
            className={cn(
              "relative isolate flex h-[60vh] min-h-80 flex-col",
              docked
                ? "wide:h-auto wide:min-h-0 wide:[grid-area:model]"
                : "wide:-mx-5 wide:-mb-4 wide:h-auto wide:min-h-0 wide:[grid-area:2/1/3/-1]",
            )}
          >
            {viewer}
          </div>
        )}

        {tray && (
          <div hidden={away} className={cn(float, "flex flex-col gap-4 wide:[grid-area:tray] wide:self-start")}>
            {tray}
          </div>
        )}

        <div hidden={away} className={cn(float, "flex flex-col gap-4 wide:[grid-area:plan] wide:self-start", fill)}>
          {!webgl && (
            <p role="note" className="border border-dashed bg-card px-3 py-2 text-sm text-muted-foreground">
              The 3D model needs WebGL, which this browser can&apos;t start, so the plan is shown here instead.
            </p>
          )}
          {plan}
        </div>

        {(bots || history) && (
          <div hidden={away} className={cn(float, "flex flex-col gap-4 wide:[grid-area:bots] wide:self-start", fill)}>
            {bots}
            {history}
          </div>
        )}
      </main>
    </div>
  );
}
