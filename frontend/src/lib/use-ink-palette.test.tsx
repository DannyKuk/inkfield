import { renderToString } from "react-dom/server";
import { afterEach, expect, test, vi } from "vitest";
import { DrawPage } from "@/components/draw-page";
import { LIGHT_INK } from "@/lib/ink-model";
import { useInkPalette } from "./use-ink-palette";

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: vi.fn() }), usePathname: () => "/" }));

afterEach(() => vi.unstubAllGlobals());

function Paper() {
  return <p>{useInkPalette().paper}</p>;
}

test("on the server, where there is no document, the palette is the light one", () => {
  vi.stubGlobal("document", undefined);
  expect(renderToString(<Paper />)).toContain(LIGHT_INK.paper);
});

test("the draw page renders on the server without throwing, preview sheet included", () => {
  vi.stubGlobal("document", undefined);
  expect(renderToString(<DrawPage />)).toContain("3D preview");
});
