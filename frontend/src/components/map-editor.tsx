"use client";

import { Minus, Plus } from "lucide-react";
import { useState } from "react";
import type { ReactNode } from "react";
import { EditorCanvas } from "@/components/editor-canvas";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from "@/components/ui/tooltip";
import { draftFrom, initEditor, setTool } from "@/lib/editor";
import type { Draft, EditorState, Point, Tool } from "@/lib/editor";
import { sameDraft, sizeText } from "@/lib/editor/draft";
import { GRID } from "@/lib/editor/geometry";
import {
  MAX_ZOOM,
  MIN_ZOOM,
  ZOOM_STEP,
  cursorText,
  initialViewport,
  windowOf,
  zoomAt,
  zoomText,
} from "@/lib/editor/view";
import type { Viewport } from "@/lib/editor/view";
import type { Layout } from "@/lib/layout";

const TOOLS: { tool: Tool; label: string; name: string; hint: string }[] = [
  { tool: "select", label: "Select", name: "Select", hint: "Move or resize a wall end, a cover or a marker" },
  { tool: "wall", label: "Wall", name: "Wall", hint: "Click to start, click again for each wall. Click the last point twice to stop" },
  { tool: "low", label: "Low", name: "Low cover", hint: "Low cover: click its corners, then click the first corner to close it" },
  { tool: "full", label: "Full", name: "Full cover", hint: "Full cover: click its corners, then click the first corner to close it" },
  { tool: "A", label: "A", name: "Spawn A", hint: "Place spawn A" },
  { tool: "B", label: "B", name: "Spawn B", hint: "Place spawn B" },
  { tool: "X", label: "X", name: "Objective X", hint: "Place the objective X" },
  { tool: "erase", label: "Erase", name: "Erase", hint: "Click a wall, a cover or a marker to remove it" },
];

/** The editor in place of the 2D map: tools, canvas with pan and zoom, status line. Saving comes in through `footer`. */
export function MapEditor({
  layout,
  onCancel,
  footer,
}: {
  layout: Layout;
  /** Called once the user has left the editor, after confirming if there were edits. */
  onCancel: () => void;
  /** Extra footer buttons, given the map as edited so far. */
  footer?: (draft: Draft, dirty: boolean) => ReactNode;
}) {
  const [start] = useState(() => draftFrom(layout));
  const [state, setState] = useState<EditorState>(() => initEditor(start));
  const [viewport, setViewport] = useState<Viewport>(() => initialViewport(start.size_m));
  const [cursor, setCursor] = useState<Point | null>(null);
  const [asking, setAsking] = useState(false);

  const draft = state.layout;
  const dirty = !sameDraft(draft, start);
  const size = draft.size_m;
  const empty = draft.walls.length === 0 && draft.covers.length === 0;

  function zoomTo(zoom: number) {
    const box = windowOf(size, viewport);
    setViewport(zoomAt(size, viewport, zoom, [box.x + box.w / 2, box.y + box.h / 2]));
  }

  function cancel() {
    if (dirty) setAsking(true);
    else onCancel();
  }

  return (
    <section aria-label="Map editor" className="flex flex-col gap-3">
      <TooltipProvider>
        <div className="flex flex-wrap items-center justify-between gap-2">
          <ToggleGroup
            aria-label="Tools"
            variant="outline"
            spacing={1}
            value={[state.tool]}
            onValueChange={(value) => {
              const tool = value[0] as Tool | undefined;
              if (tool) setState(setTool(state, tool));
            }}
          >
            {TOOLS.map(({ tool, label, name, hint }) => (
              <Tooltip key={tool}>
                <TooltipTrigger render={<ToggleGroupItem value={tool} aria-label={name} />}>{label}</TooltipTrigger>
                <TooltipContent>{hint}</TooltipContent>
              </Tooltip>
            ))}
          </ToggleGroup>
          <div className="flex items-center gap-1" role="group" aria-label="Zoom">
            <Button variant="outline" size="icon" aria-label="Zoom out" disabled={viewport.zoom <= MIN_ZOOM} onClick={() => zoomTo(viewport.zoom / ZOOM_STEP)}>
              <Minus />
            </Button>
            <Button variant="outline" aria-label="Zoom to fit the whole map" className="min-w-16 tabular-nums" onClick={() => setViewport(initialViewport(size))}>
              {zoomText(viewport.zoom)}
            </Button>
            <Button variant="outline" size="icon" aria-label="Zoom in" disabled={viewport.zoom >= MAX_ZOOM} onClick={() => zoomTo(viewport.zoom * ZOOM_STEP)}>
              <Plus />
            </Button>
          </div>
        </div>
      </TooltipProvider>

      {empty && <p className="text-sm text-muted-foreground">Pick a tool and click on the map to start.</p>}

      <EditorCanvas state={state} onState={setState} viewport={viewport} onViewport={setViewport} onCursor={setCursor} />

      <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground tabular-nums" data-testid="editor-status">
        <span aria-label="Cursor">{cursorText(cursor)}</span>
        <span>snap {GRID} m</span>
        <span>Map {sizeText(draft)}</span>
        {viewport.zoom > 1 && <span>Scroll to zoom, hold Space and drag to move</span>}
      </p>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Button variant="outline" onClick={cancel}>
          Cancel
        </Button>
        {footer?.(draft, dirty)}
      </div>

      <Dialog open={asking} onOpenChange={setAsking}>
        <DialogContent showCloseButton={false} className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Discard your changes?</DialogTitle>
            <DialogDescription>The map goes back to how it was before you started editing.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="outline" onClick={() => setAsking(false)}>
              Keep editing
            </Button>
            <Button variant="destructive" onClick={onCancel}>
              Discard
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </section>
  );
}
