"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { HeroModel } from "@/components/hero-model";
import { SiteHeader } from "@/components/site-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { buttonVariants } from "@/components/ui/button";
import { cardsText, type DemoSketch } from "@/lib/demo";
import { loadDemoIndex } from "@/lib/demo-api";

const SHEET = "rounded-sm border border-foreground bg-card shadow-sheet";

/** The start page of the public demo: the saved runs to step through, and nothing that starts work. */
export function DemoStartPage() {
  const [runs, setRuns] = useState<DemoSketch[] | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    loadDemoIndex()
      .then((index) => current && setRuns(index.sketches))
      .catch(() => current && setFailed(true));
    return () => {
      current = false;
    };
  }, []);

  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader />
      <main className="mx-auto grid w-full max-w-[87.5rem] flex-1 content-center items-center gap-x-8 gap-y-5 px-4 pb-6 sm:px-6 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.3fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <h2 className="font-heading text-[clamp(2.25rem,4.6vw,3.75rem)] leading-[0.98] font-extrabold tracking-tight text-balance">
            Your sketch, <em className="font-hand text-[1.04em] font-normal tracking-normal text-primary not-italic">built</em> and played.
          </h2>
          <p className="max-w-[46ch] text-[0.96875rem] text-muted-foreground">
            Inkfield turns a shooter map drawn on paper into 3D, lets bots play it 8,000 rounds, and shows the smallest changes that
            make it fair.
          </p>
          <Alert>
            <AlertDescription>
              <b className="block font-semibold text-foreground">This is a demo.</b>
              Step through a run saved earlier, from the photo to the 3D scene. You send the reader&apos;s answer and pick the
              first fix yourself; each choice leads to its own saved result. Nothing is uploaded or sent. Run the app yourself
              to try your own sketch.
            </AlertDescription>
          </Alert>
        </div>

        <div className="relative min-w-0">
          <HeroModel className="block h-auto w-full" />
        </div>

        <section aria-label="Saved runs" className="grid min-w-0 gap-3 sm:grid-cols-2 lg:col-span-full">
          {runs?.map((run) => (
            <div key={run.id} className={`${SHEET} flex items-center gap-3 p-3`}>
              {/* A plain img: the sample photo, any size. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img src={run.photo} alt={`The ${run.title.toLowerCase()}`} className="aspect-4/3 w-28 shrink-0 border object-cover" />
              <div className="mr-auto min-w-0">
                <small className="block font-mono text-[0.6875rem] text-muted-foreground">saved run</small>
                <b className="block text-sm leading-tight font-semibold">{run.title}</b>
                <span className="mt-1 block text-xs text-muted-foreground">{run.note}</span>
                <span className="mt-1 block text-xs text-muted-foreground">
                  Fix round 1: {cardsText(run.paths.length - 1)} or Skip, each with its own saved result.
                </span>
              </div>
              <Link
                href={`/runs/${encodeURIComponent(run.id)}`}
                className={buttonVariants({ variant: "default", size: "sm" })}
                aria-label={`Step through the ${run.title.toLowerCase()}`}
              >
                Step through it
              </Link>
            </div>
          ))}
          {runs === null && !failed && <p className="text-sm text-muted-foreground">Loading the saved runs…</p>}
          {runs?.length === 0 && <p className="text-sm text-muted-foreground">No saved runs are installed.</p>}
        </section>

        {failed && (
          <Alert variant="destructive" className="lg:col-span-full">
            <AlertDescription>
              <b className="block font-semibold text-foreground">The saved runs couldn&apos;t be loaded.</b>
              Reload the page in a moment.
            </AlertDescription>
          </Alert>
        )}
      </main>
    </div>
  );
}

/** Drawing a map starts work, so the demo shows this instead of the editor. */
export function DemoClosedPage() {
  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader />
      <main className="mx-auto flex w-full max-w-xl flex-1 flex-col justify-center gap-4 px-4 pb-6">
        <Alert>
          <AlertDescription>
            <b className="block font-semibold text-foreground">This is a demo.</b>
            Drawing a map is turned off here; the demo only shows saved runs. Run the app yourself to draw one.
          </AlertDescription>
        </Alert>
        <Link href="/" className={buttonVariants({ variant: "outline", size: "sm" }) + " w-fit"}>
          Back to the saved runs
        </Link>
      </main>
    </div>
  );
}
