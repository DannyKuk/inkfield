"use client";

import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { StageTimeline } from "@/components/stage-timeline";
import { ThemeToggle } from "@/components/theme-toggle";
import { cn } from "@/lib/utils";

type PanelName = "2d" | "3d";

function Panel({
  title,
  empty,
  visibleOnNarrow,
  children,
}: {
  title: string;
  empty: string;
  visibleOnNarrow: boolean;
  children?: React.ReactNode;
}) {
  return (
    <Card
      aria-label={title}
      className={cn("min-h-80 md:flex md:min-h-0", visibleOnNarrow ? "flex" : "hidden")}
    >
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent className="flex flex-1 flex-col">
        {children ?? (
          <div className="flex flex-1 items-center justify-center rounded-lg border border-dashed p-6 text-center">
            <CardDescription>{empty}</CardDescription>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

// The page layout every UI ticket fills in (docs/ui.md, "Run view").
// Below md the 2D and 3D panels share the space through tabs; each panel exists once.
export function AppShell() {
  const [narrowPanel, setNarrowPanel] = useState<PanelName>("2d");

  return (
    <div className="flex min-h-screen flex-col">
      <header className="flex items-center justify-between gap-3 border-b px-4 py-3 sm:px-6">
        <h1 className="text-lg font-semibold">Map prototyper</h1>
        <div className="flex items-center gap-2">
          <Button variant="outline" disabled>
            New map
          </Button>
          <ThemeToggle />
        </div>
      </header>

      <main className="mx-auto flex w-full max-w-screen-2xl flex-1 flex-col gap-4 p-4 sm:px-6">
        <section aria-label="Stage timeline">
          <StageTimeline />
        </section>

        <Tabs
          className="md:hidden"
          value={narrowPanel}
          onValueChange={(value) => setNarrowPanel(value as PanelName)}
        >
          <TabsList className="w-full">
            <TabsTrigger value="2d">2D map</TabsTrigger>
            <TabsTrigger value="3d">3D map</TabsTrigger>
          </TabsList>
        </Tabs>

        <section className="grid flex-1 gap-4 md:grid-cols-2" aria-label="Map views">
          <Panel
            title="2D map"
            empty="The map appears here once the sketch is read."
            visibleOnNarrow={narrowPanel === "2d"}
          />
          <Panel
            title="3D map"
            empty="The 3D map appears when the scene is built."
            visibleOnNarrow={narrowPanel === "3d"}
          />
        </section>

        <section aria-label="Fix rounds">
          <Card size="sm">
            <CardContent className="text-sm text-muted-foreground">
              Fix rounds: approval cards will appear here.
            </CardContent>
          </Card>
        </section>
      </main>
    </div>
  );
}
