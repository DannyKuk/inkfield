import { cn } from "@/lib/utils";

/** A paper sheet floating over the model: a title row, then the body. */
export function Sheet({
  title,
  meta,
  actions,
  label,
  pinned = false,
  titleId,
  className,
  children,
}: {
  title: React.ReactNode;
  /** Small mono text right of the title, such as "600 rounds". */
  meta?: React.ReactNode;
  /** Buttons at the right end of the title row. */
  actions?: React.ReactNode;
  /** The region's name; defaults to a text title, null leaves the sheet unnamed (its content names itself). */
  label?: string | null;
  /** The title row stays in view while a scrolling parent scrolls the sheet. */
  pinned?: boolean;
  /** The title's id, for a dialog that is named by it. */
  titleId?: string;
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <section
      aria-label={label === null ? undefined : (label ?? (typeof title === "string" ? title : undefined))}
      className={cn("flex min-h-0 flex-col border border-foreground bg-card text-card-foreground shadow-sheet", className)}
    >
      <div className={cn("flex min-h-11 items-center gap-2 border-b px-3.5 py-2", pinned && "sticky top-0 z-10 bg-card")}>
        <h2 id={titleId} className="mr-auto font-heading text-base font-semibold">{title}</h2>
        {meta && <span className="font-mono text-xs text-muted-foreground">{meta}</span>}
        {actions}
      </div>
      {children}
    </section>
  );
}
