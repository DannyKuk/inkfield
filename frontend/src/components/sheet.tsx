import { cn } from "@/lib/utils";

/** A paper sheet floating over the model: a title row, then the body. */
export function Sheet({
  title,
  meta,
  actions,
  label,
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
  className?: string;
  children?: React.ReactNode;
}) {
  return (
    <section
      aria-label={label === null ? undefined : (label ?? (typeof title === "string" ? title : undefined))}
      className={cn("flex min-h-0 flex-col border border-foreground bg-card text-card-foreground shadow-sheet", className)}
    >
      <div className="flex min-h-11 items-center gap-2 border-b px-3.5 py-2">
        <h2 className="mr-auto font-heading text-base font-semibold">{title}</h2>
        {meta && <span className="font-mono text-xs text-muted-foreground">{meta}</span>}
        {actions}
      </div>
      {children}
    </section>
  );
}
