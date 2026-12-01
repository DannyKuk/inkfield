"use client";

import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { SiteHeader } from "@/components/site-header";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { createApi } from "@/lib/api";
import { canRetry, checkImageFile, SAMPLES, startErrorMessage } from "@/lib/start-run";
import { cn } from "@/lib/utils";

// What is being started: "upload" for the user's file, else a sample's id.
type Source = "upload" | (typeof SAMPLES)[number]["id"];

export function StartPage() {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<Source | null>(null);
  // A failed start can be tried again; a refused file cannot (choose another).
  const [error, setError] = useState<{ message: string; retry?: () => void } | null>(null);
  const [dragging, setDragging] = useState(false);

  async function start(source: Source, getImage: () => Promise<File>) {
    setError(null);
    setBusy(source);
    try {
      const run = await createApi().createRunFromImage(await getImage());
      router.push(`/runs/${encodeURIComponent(run.id)}`);
    } catch (failed) {
      setError({
        message: startErrorMessage(failed),
        retry: canRetry(failed) ? () => void start(source, getImage) : undefined,
      });
      setBusy(null);
    }
    // On success the page navigates away; the buttons stay disabled until it does.
  }

  function chooseFile(file: File | undefined) {
    if (!file) return;
    const refused = checkImageFile(file);
    if (refused) {
      setError({ message: refused });
      return;
    }
    void start("upload", async () => file);
  }

  function startSample(sample: (typeof SAMPLES)[number]) {
    void start(sample.id, async () => {
      const response = await fetch(sample.src);
      if (!response.ok) throw new Error("sample not found");
      return new File([await response.blob()], `${sample.id}.png`, { type: "image/png" });
    });
  }

  return (
    <div className="flex min-h-screen flex-col">
      <SiteHeader />
      <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-6 p-4 sm:px-6 sm:py-8">
        <p className="font-heading text-xl leading-snug tracking-tight text-foreground">
          Turn a sketch of a shooter map into a 3D map, playtested by bots.
        </p>

        <section aria-label="Upload a sketch" className="flex flex-col gap-3">
          <div
            onDragOver={(event) => {
              event.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(event) => {
              event.preventDefault();
              setDragging(false);
              if (!busy) chooseFile(event.dataTransfer.files[0]);
            }}
            className={cn(
              "flex flex-col items-center gap-3 rounded-xl border-2 border-dashed p-8 text-center",
              dragging && "border-primary bg-muted",
            )}
          >
            <p className="font-medium">Drop a photo of your sketch here, or</p>
            <Button onClick={() => input.current?.click()} disabled={busy !== null}>
              Choose photo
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
            <p className="text-sm text-muted-foreground">PNG, JPG or HEIC, up to 15 MB</p>
            <p className="text-sm text-muted-foreground">
              Location and camera data are removed on upload.
            </p>
            {busy === "upload" && <Uploading />}
          </div>

          {error && (
            <Alert variant="destructive">
              <AlertDescription className="flex flex-wrap items-center justify-between gap-2">
                {error.message}
                {error.retry && (
                  <Button variant="outline" size="sm" onClick={error.retry}>
                    Try again
                  </Button>
                )}
              </AlertDescription>
            </Alert>
          )}
        </section>

        <section aria-label="Samples" className="flex flex-col gap-3">
          <h2 className="font-medium">Or try a sample</h2>
          <div className="grid gap-4 sm:grid-cols-2">
            {SAMPLES.map((sample) => (
              <Card key={sample.id} size="sm">
                <CardHeader>
                  <CardTitle>{sample.name}</CardTitle>
                </CardHeader>
                <CardContent>
                  {/* A plain img: the file is small and already in /public. */}
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={sample.src}
                    alt={`${sample.name} of a shooter map`}
                    className="aspect-4/3 w-full rounded-md border object-cover"
                  />
                </CardContent>
                <CardFooter className="flex flex-col items-stretch gap-2">
                  {busy === sample.id && <Uploading />}
                  <Button
                    variant="outline"
                    onClick={() => startSample(sample)}
                    disabled={busy !== null}
                    aria-label={`Use the ${sample.name.toLowerCase()} sample`}
                  >
                    Use this sample
                  </Button>
                </CardFooter>
              </Card>
            ))}
          </div>
        </section>

        <section aria-label="Draw a map" className="flex flex-wrap items-center gap-3">
          <h2 className="font-medium">Or draw in the browser</h2>
          <Button variant="outline" onClick={() => router.push("/draw")} disabled={busy !== null}>
            Draw a map
          </Button>
        </section>
      </main>
    </div>
  );
}

function Uploading() {
  return (
    <p role="status" className="flex items-center gap-2 text-sm font-medium">
      <Loader2 className="size-4 animate-spin" aria-hidden />
      Uploading…
    </p>
  );
}
