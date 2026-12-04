import type { TriedIdea } from "@/lib/api";

/** The ideas a round tried that made no card, each with why; a fold, closed until asked. */
export function TriedIdeas({ tried, more = 0 }: { tried?: readonly TriedIdea[]; more?: number }) {
  if (!tried?.length) return null;
  return (
    <details className="text-sm" data-testid="tried-ideas">
      <summary className="cursor-pointer text-xs underline-offset-2 hover:underline">What the agent tried</summary>
      <ul aria-label="Ideas the agent tried" className="mt-2 flex flex-col gap-2">
        {tried.map((t, i) => (
          <li key={i} className="border-l-2 pl-3">
            <span className="font-medium">{t.idea}</span>
            <span className="block text-muted-foreground">{t.reason}</span>
          </li>
        ))}
        {more > 0 && (
          <li className="text-muted-foreground">
            and {more} more {more === 1 ? "idea" : "ideas"}
          </li>
        )}
      </ul>
    </details>
  );
}
