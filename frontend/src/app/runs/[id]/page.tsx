import { DemoRun } from "@/components/demo-run";
import { RunView } from "@/components/run-view";
import { isDemo } from "@/lib/demo";

export default async function RunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return isDemo() ? <DemoRun sketch={id} /> : <RunView runId={id} />;
}
