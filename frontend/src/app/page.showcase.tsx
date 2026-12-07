import { Logo } from "@/components/logo";
import { RecordedRun } from "@/components/showcase/recorded-run";
import { loadBundles } from "@/lib/showcase/load";

export default function Showcase() {
  const [bundle] = loadBundles();
  return (
    <main className="mx-auto flex max-w-4xl flex-col gap-6 p-6">
      <header className="flex flex-col gap-1">
        <Logo />
        <p className="text-sm text-muted-foreground">Sketch a shooter map, playtest it with bots. The results below are recorded; no model runs on this page.</p>
      </header>
      {bundle ? <RecordedRun bundle={bundle} /> : <p>No saved run yet.</p>}
    </main>
  );
}
