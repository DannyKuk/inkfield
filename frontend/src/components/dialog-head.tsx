import { DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";

/** A dialog's top: a small ruled line, the title, then a quiet sentence, with a rule under it. */
export function DialogHead({
  eyebrow,
  title,
  description,
}: {
  eyebrow?: string;
  title: React.ReactNode;
  description?: React.ReactNode;
}) {
  return (
    <DialogHeader className="-mx-4 -mt-4 gap-1 border-b px-4 pt-4 pb-3 pr-12">
      {eyebrow && <p className="eyebrow">{eyebrow}</p>}
      <DialogTitle>{title}</DialogTitle>
      {description && <DialogDescription>{description}</DialogDescription>}
    </DialogHeader>
  );
}
