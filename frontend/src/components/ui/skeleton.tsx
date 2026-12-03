import { cn } from "cn"

function Skeleton({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="skeleton"
      className={cn("animate-pulse rounded-sm border border-dashed bg-[repeating-linear-gradient(-45deg,var(--grid)_0_6px,transparent_6px_12px)]", className)}
      {...props}
    />
  )
}

export { Skeleton }
