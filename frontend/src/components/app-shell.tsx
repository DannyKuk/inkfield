"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { buttonVariants } from "@/components/ui/button";
import { SiteHeader } from "@/components/site-header";
import { ClearanceContext, NO_CLEARANCE, SidesContext, StripContext } from "@/lib/model-clearance";
import { useWebgl } from "@/lib/webgl";
import { cn } from "@/lib/utils";

/**
 * The run view: the model fills the screen and the sheets float over it, in every stage.
 * A tray (the working fix round, or the hidden round's pill) floats at the bottom of the model; a takeover (the editor) replaces it all.
 * The stage strip floats at the top centre, the sheets at the sides below the model's toolbar. Without WebGL the plan takes the model's place.
 * Below 1100 px everything stacks in reading order.
 */
export function AppShell({
  timeline,
  viewer,
  plan,
  bots,
  history,
  tray,
  takeover,
  notice,
}: {
  /** In the header, before New map: the run's sample-data marker. */
  notice?: React.ReactNode;
  /** The stage strip, a panel floating at the top centre. */
  timeline: React.ReactNode;
  /** The 3D model; it fills the run view and is never mounted without WebGL. */
  viewer?: React.ReactNode;
  /** The plan and rules sheet, left. */
  plan?: React.ReactNode;
  /** The bots sheet, right. */
  bots?: React.ReactNode;
  /** Under the bots. */
  history?: React.ReactNode;
  /** A small card floating at the bottom centre of the model; the model does not make room for it. */
  tray?: React.ReactNode;
  /** Replaces everything under the stage strip while set; the rest stays mounted, hidden, so it comes back as it was. */
  takeover?: React.ReactNode;
}) {
  const webgl = useWebgl();
  const away = !!takeover;
  const [clearance, setClearance] = useState(NO_CLEARANCE);
  const [stripEl, setStripEl] = useState<HTMLElement | null>(null);
  const strip = useMemo(() => ({ el: stripEl, set: setStripEl }), [stripEl]);
  const [leftEl, setLeftEl] = useState<HTMLElement | null>(null);
  const [rightEl, setRightEl] = useState<HTMLElement | null>(null);
  const sides = useMemo(() => ({ left: leftEl, right: rightEl, setLeft: setLeftEl, setRight: setRightEl }), [leftEl, rightEl]);
  const layout = away
    ? ""
    : webgl
      ? "wide:grid wide:h-full wide:grid-cols-[minmax(17rem,22rem)_minmax(var(--strip-w),1fr)_minmax(16rem,20rem)] wide:grid-rows-[auto_minmax(0,1fr)] wide:overflow-hidden wide:[grid-template-areas:'plan_stages_bots'_'plan_tray_bots']"
      : tray
        ? "wide:grid wide:h-full wide:grid-cols-[minmax(0,1fr)_20rem] wide:grid-rows-[auto_auto_minmax(0,1fr)] wide:[grid-template-areas:'stages_stages'_'tray_tray'_'plan_bots']"
        : "wide:grid wide:h-full wide:grid-cols-[minmax(0,1fr)_20rem] wide:grid-rows-[auto_minmax(0,1fr)] wide:[grid-template-areas:'stages_stages'_'plan_bots']";
  // Over the model a sheet only covers itself, so drags on the free space reach the model.
  const float = "relative z-10 pointer-events-none *:pointer-events-auto *:shrink-0";
  // The strip's section does not force its children to take clicks: the strip and the details panel choose their own cards.
  const stripLayer = "relative z-10 pointer-events-none *:shrink-0";
  // Over the model the sheets start below its toolbar, whatever height those have.
  const fill = (side: "left" | "right") =>
    webgl
      ? side === "left"
        ? "wide:mt-(--clear-left) wide:max-h-[calc(100%-var(--clear-left))] wide:overflow-y-auto"
        : "wide:mt-(--clear-right) wide:max-h-[calc(100%-var(--clear-right))] wide:overflow-y-auto"
      : "wide:max-h-full wide:overflow-y-auto";
  // The model starts at the top of main, one padding above the sheets' row. --strip-w is the stage strip's width, which the model's toolbar leaves free.
  const clear = {
    "--clear-left": `max(3rem, ${Math.max(0, clearance.left - 16)}px)`,
    "--clear-right": `max(3rem, ${Math.max(0, clearance.right - 16)}px)`,
    "--strip-w": "30rem",
  } as React.CSSProperties;

  return (
    <div className="flex h-dvh flex-col">
      <SiteHeader>
        {notice}
        <Link href="/evals" className={buttonVariants({ variant: "outline" })}>
          Evals
        </Link>
        <Link href="/" className={buttonVariants({ variant: "outline" })}>
          New map
        </Link>
      </SiteHeader>

      <ClearanceContext.Provider value={setClearance}>
        <StripContext.Provider value={strip}>
        <SidesContext.Provider value={sides}>
        <main
          data-layout={away ? "takeover" : "model"}
          data-webgl={webgl ? "on" : "off"}
          style={clear}
          className={cn("relative flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto p-4 *:shrink-0 sm:px-5", layout)}
        >
          <section
            aria-label="Stage timeline"
            // z-20: the strip floats over the model, and the stage details open over the sheets
            // -mt-2 lines its top up with the model's toolbar
            className={cn(
              stripLayer,
              "z-20 flex flex-col items-center gap-3 wide:[grid-area:stages] wide:w-full",
              webgl && !away && "wide:-mt-2",
            )}
          >
            {timeline}
          </section>

          {takeover}

          {/* Its own layer behind everything, edge to edge under the header; the strip and the sheets float over it. */}
          {webgl && (
            <div
              role="region"
              aria-label="3D model"
              hidden={away}
              className="relative isolate flex h-[60vh] min-h-80 flex-col wide:-mx-5 wide:-my-4 wide:h-auto wide:min-h-0 wide:[grid-area:1/1/-1/-1]"
            >
              {viewer}
            </div>
          )}

          {tray && (
            <div
              hidden={away}
              className={cn(
                float,
                "flex flex-col gap-4 wide:[grid-area:tray] wide:w-full wide:max-w-[40rem] wide:justify-self-center",
                // Above the hint under the model, which is centred too.
                webgl ? "wide:mb-9 wide:self-end" : "wide:self-start",
              )}
            >
              {tray}
            </div>
          )}

          <div ref={setLeftEl} hidden={away} className={cn(float, "flex flex-col gap-4 wide:[grid-area:plan] wide:self-start", fill("left"))}>
            {!webgl && (
              <p role="note" className="border border-dashed bg-card px-3 py-2 text-sm text-muted-foreground">
                The 3D model needs WebGL, which this browser can&apos;t start, so the plan is shown here instead.
              </p>
            )}
            {plan}
          </div>

          {(bots || history) && (
            <div ref={setRightEl} hidden={away} className={cn(float, "flex flex-col gap-4 wide:[grid-area:bots] wide:self-start", fill("right"))}>
              {bots}
              {history}
            </div>
          )}
        </main>
        </SidesContext.Provider>
        </StripContext.Provider>
      </ClearanceContext.Provider>
    </div>
  );
}
