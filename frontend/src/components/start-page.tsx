"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2, Pencil, Upload } from "lucide-react";
import { DemoStartPage } from "@/components/demo-start-page";
import { HeroModel } from "@/components/hero-model";
import { SiteHeader } from "@/components/site-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { createApi } from "@/lib/api";
import { isDemo } from "@/lib/demo";
import { canRetry, checkImageFile, SAMPLES, startErrorMessage } from "@/lib/start-run";
import { cn } from "@/lib/utils";

// What is being started: "upload" for the user's file, else a sample's id.
type Source = "upload" | (typeof SAMPLES)[number]["id"];

const SHEET = "rounded-sm border border-foreground bg-card shadow-sheet";

export function StartPage() {
  return isDemo() ? <DemoStartPage /> : <FullStartPage />;
}

function FullStartPage() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<Source | null>(null);
  const [busyName, setBusyName] = useState("");
  // A failed start can be tried again; a refused file cannot (choose another).
  const [error, setError] = useState<{ title: string; detail: string; retry?: () => void } | null>(null);
  const [dragging, setDragging] = useState(false);

  async function start(source: Source, name: string, getImage: () => Promise<File>) {
    setError(null);
    setBusy(source);
    setBusyName(name);
    let sent: File | undefined;
    try {
      sent = await getImage();
      const run = await createApi().createRunFromImage(sent);
      router.push(`/runs/${encodeURIComponent(run.id)}`);
    } catch (failed) {
      setError({
        ...startErrorMessage(failed, sent ?? { name }),
        retry: canRetry(failed) ? () => void start(source, name, getImage) : undefined,
      });
      setBusy(null);
    }
    // On success the page navigates away; the buttons stay disabled until it does.
  }

  function chooseFile(file: File | undefined) {
    if (!file) return;
    const refused = checkImageFile(file);
    if (refused) {
      setError(refused);
      return;
    }
    void start("upload", file.name, async () => file);
  }

  function startSample(sample: (typeof SAMPLES)[number]) {
    void start(sample.id, `${sample.id}.png`, async () => {
      const response = await fetch(sample.src);
      if (!response.ok) throw new Error("sample not found");
      return new File([await response.blob()], `${sample.id}.png`, { type: "image/png" });
    });
  }

  const draw = () => router.push("/draw");

  return (
    <div
      className="flex min-h-screen flex-col"
      // The whole page takes a dropped photo; only a file being dragged counts.
      onDragOver={(event) => {
        if (!Array.from(event.dataTransfer?.types ?? []).includes("Files")) return;
        event.preventDefault();
        setDragging(true);
      }}
      onDragLeave={(event) => {
        if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setDragging(false);
      }}
      onDrop={(event) => {
        event.preventDefault();
        setDragging(false);
        if (!busy) chooseFile(event.dataTransfer.files[0]);
      }}
    >
      <SiteHeader>
        <Button variant="ghost" size="sm" onClick={draw} disabled={busy !== null}>
          <Pencil /> Draw a map
        </Button>
      </SiteHeader>

      <main className="mx-auto grid w-full max-w-[87.5rem] flex-1 content-center items-center gap-x-8 gap-y-5 px-4 pb-6 sm:px-6 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.3fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <h2 className="font-heading text-[clamp(2.25rem,4.6vw,3.75rem)] leading-[0.98] font-extrabold tracking-tight text-balance">
            Your sketch, <em className="font-hand text-[1.04em] font-normal tracking-normal text-primary not-italic">built</em> and played.
          </h2>
          <p className="max-w-[46ch] text-[0.96875rem] text-muted-foreground">
            Photograph a shooter map you drew on paper, or draw one here. Inkfield draws it up in 3D, lets bots play it 8,000
            rounds (half with the sides swapped), and shows the smallest changes that make it fair. You approve each one.
          </p>
          <div className="flex flex-wrap gap-2.5">
            <Button size="lg" onClick={() => input.current?.click()} disabled={busy !== null}>
              <Upload /> Upload a photo
            </Button>
            <Button size="lg" variant="outline" onClick={draw} disabled={busy !== null}>
              <Pencil /> Draw a map
            </Button>
          </div>
          <ul className="grid w-max max-w-full grid-flow-col divide-x divide-foreground border border-foreground bg-card font-mono text-[0.6875rem] leading-snug">
            <li className="px-2 py-1.5">PNG, JPG, HEIC</li>
            <li className="px-2 py-1.5">up to 15 MB</li>
            <li className="px-2 py-1.5">location data removed</li>
          </ul>
        </div>

        <div className="relative min-w-0">
          <HeroModel className="block h-auto w-full" />
          {/* A plain img: the file is small and already in /public. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src="/samples/whiteboard-sketch.png"
            alt="The whiteboard photo the model above was drawn from"
            className="absolute bottom-[6%] left-[1%] w-[28%] -rotate-5 border-4 border-card shadow-sheet outline outline-1 outline-foreground"
          />
          <span className="hand-note absolute bottom-[4%] left-[30%] hidden text-base lg:block">drawn from this photo</span>
        </div>

        <section aria-label="Ways in" className="grid min-w-0 gap-3 sm:grid-cols-2 lg:col-span-full lg:grid-cols-[1.5fr_1fr_1fr_1fr]">
          <div
            className={cn(
              SHEET,
              "flex items-center gap-2.5 border-dashed py-2.5 pr-2.5 pl-4 shadow-none sm:col-span-2 lg:col-span-1",
              busy !== null && "border-solid border-primary",
            )}
          >
            {busy !== null ? (
              <Uploading name={busyName} className="mr-auto" />
            ) : (
              <span className="mr-auto text-[0.84375rem] text-muted-foreground">Or drop a photo anywhere on this page</span>
            )}
            <Button variant="outline" size="sm" onClick={() => input.current?.click()} disabled={busy !== null}>
              <Upload /> Choose photo
            </Button>
            <input
              ref={input}
              data-testid="file-input"
              type="file"
              accept=".png,.jpg,.jpeg,.heic,image/png,image/jpeg,image/heic"
              className="hidden"
              tabIndex={-1}
              onChange={(event) => {
                chooseFile(event.target.files?.[0]);
                event.target.value = ""; // the same file can be chosen again
              }}
            />
          </div>

          {SAMPLES.map((sample) => (
            <div key={sample.id} className={cn(SHEET, "flex items-center gap-3 py-2 pr-3 pl-2", busy !== null && busy !== sample.id && "opacity-50")}>
              {/* A plain img: the file is small and already in /public. */}
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={sample.src}
                alt={`${sample.name} of a shooter map`}
                className="h-[3.375rem] w-[4.75rem] shrink-0 border object-cover"
              />
              <div className="mr-auto min-w-0">
                <small className="block font-mono text-[0.6875rem] text-muted-foreground">sample</small>
                <b className="block text-sm leading-tight font-semibold">{sample.name}</b>
              </div>
              <Button
                variant="outline"
                size="sm"
                onClick={() => startSample(sample)}
                disabled={busy !== null}
                aria-label={`Use the ${sample.name.toLowerCase()} sample`}
              >
                Use
              </Button>
            </div>
          ))}

          <div className={cn(SHEET, "flex items-center gap-3 py-2 pr-3 pl-2.5", busy !== null && "opacity-50")}>
            <svg viewBox="0 0 76 54" aria-hidden className="h-[3.375rem] w-[4.75rem] shrink-0 border bg-graph bg-[length:1.1875rem_1.1875rem]">
              <rect x="6" y="6" width="64" height="42" fill="none" stroke="var(--foreground)" strokeWidth="2" />
            </svg>
            <div className="mr-auto">
              <small className="block font-mono text-[0.6875rem] text-muted-foreground">no photo?</small>
              <b className="block text-sm leading-tight font-semibold">Draw a map</b>
            </div>
            <Button variant="outline" size="icon-sm" onClick={draw} disabled={busy !== null} aria-label="Draw a map">
              <Pencil />
            </Button>
          </div>
        </section>

        {error && (
          <Alert variant="destructive" className="lg:col-span-full">
            <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
              <span>
                <b className="block font-semibold text-foreground">{error.title}</b>
                {error.detail}
              </span>
              {error.retry && (
                <Button variant="outline" size="sm" onClick={error.retry}>
                  Try again
                </Button>
              )}
            </AlertDescription>
          </Alert>
        )}
      </main>

      {dragging && (
        <div
          aria-hidden
          className="pointer-events-none fixed inset-3 z-50 grid place-items-center border-2 border-dashed border-primary bg-accent/70 p-4 text-center"
        >
          <div>
            <b className="hand-note block text-3xl">Drop to read this sketch</b>
            <span className="text-sm text-muted-foreground">
              One photo of a map drawn on paper. Location data is removed first.
            </span>
          </div>
        </div>
      )}
    </div>
  );
}

function Uploading({ name, className }: { name: string; className?: string }) {
  return (
    <p role="status" className={cn("flex items-center gap-2 text-sm font-medium", className)}>
      <Loader2 className="size-4 animate-spin text-primary" aria-hidden />
      Uploading {name}…
    </p>
  );
}
