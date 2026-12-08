import { DemoClosedPage } from "@/components/demo-start-page";
import { DrawPage } from "@/components/draw-page";
import { isDemo } from "@/lib/demo";

export default function Draw() {
  return isDemo() ? <DemoClosedPage /> : <DrawPage />;
}
