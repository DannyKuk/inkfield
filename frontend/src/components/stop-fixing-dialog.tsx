"use client";

import { DialogHead } from "@/components/dialog-head";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";

/** Asks before fix rounds end; Cancel leaves everything as it was. */
export function StopFixingDialog({
  open,
  onOpenChange,
  onConfirm,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onConfirm: () => void;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent showCloseButton={false} className="sm:max-w-md">
        <DialogHead
          title="Keep the map as it is now?"
          description="No more fix rounds run. The 3D scene is built from the map as it is now."
        />
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={onConfirm}>Keep map and stop</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
