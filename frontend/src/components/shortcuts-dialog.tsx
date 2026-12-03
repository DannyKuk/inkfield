"use client";

import { DialogHead } from "@/components/dialog-head";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { modifierName, shortcutList } from "@/lib/editor/keys";

/** The editor's keys in a list. */
export function ShortcutsDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent showCloseButton={false} className="sm:max-w-lg">
        <DialogHead eyebrow="Editor" title="Keyboard shortcuts" />
        <table className="w-full text-sm">
          <tbody>
            {shortcutList(modifierName()).map(({ keys, action }) => (
              <tr key={keys} className="border-b border-dashed last:border-0">
                <th scope="row" className="py-1.5 pr-4 text-left font-normal whitespace-nowrap">
                  <kbd className="rounded-sm border border-foreground/40 bg-muted px-1.5 py-0.5 font-mono text-xs">{keys}</kbd>
                </th>
                <td className="py-1.5 text-muted-foreground">{action}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
