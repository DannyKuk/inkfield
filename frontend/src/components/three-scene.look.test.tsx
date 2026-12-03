import { act, render } from "@testing-library/react";
import { Group } from "three";
import { afterEach, expect, test, vi } from "vitest";
import ThreeScene from "@/components/three-scene";
import { sceneLook, type SceneLook } from "@/lib/scene-look";

// jsdom has no WebGL: the canvas just shows its children, and the backdrop is a stand-in that records its look.
const seen = vi.hoisted(() => ({ looks: [] as unknown[] }));
vi.mock("@react-three/fiber", async () => {
  const { PerspectiveCamera } = await import("three");
  const state = { invalidate: () => {}, camera: new PerspectiveCamera(), size: { width: 100, height: 100 } };
  return {
    Canvas: ({ children }: { children: React.ReactNode }) => <div data-testid="canvas">{children}</div>,
    useThree: (pick: (s: object) => unknown) => pick(state),
    useFrame: () => {},
  };
});
vi.mock("@react-three/drei", () => ({ OrbitControls: () => null, PointerLockControls: () => null }));
vi.mock("@/components/themed-backdrop", () => ({
  ThemedBackdrop: ({ look }: { look: SceneLook }) => {
    seen.looks.push(look);
    return <div data-testid="backdrop">{look.skyHorizon}</div>;
  },
}));

afterEach(() => {
  document.documentElement.classList.remove("dark");
  seen.looks.length = 0;
});

function scene(theme: string | null) {
  return (
    <ThreeScene model={new Group()} sky="#abcdef" theme={theme} mode="orbit" onLockChange={() => {}} lockRef={{ current: null }} />
  );
}

test("a theme gets its light look, and the dark one the moment the page turns dark", async () => {
  const { getByTestId } = render(scene("desert"));
  expect(getByTestId("backdrop")).toHaveTextContent(sceneLook("desert", false, "#abcdef").skyHorizon);
  await act(async () => document.documentElement.classList.add("dark"));
  expect(getByTestId("backdrop")).toHaveTextContent(sceneLook("desert", true, "#abcdef").skyHorizon);
  expect(sceneLook("desert", true, null).skyHorizon).not.toBe(sceneLook("desert", false, null).skyHorizon);
});

test("a dark page already at the first draw starts with the dark look", () => {
  document.documentElement.classList.add("dark");
  seen.looks.length = 0;
  render(scene("industrial"));
  expect(seen.looks[0]).toEqual(sceneLook("industrial", true, "#abcdef"));
});

test("with no theme (the ink look) there is no backdrop, dark or not", async () => {
  const { queryByTestId } = render(scene(null));
  expect(queryByTestId("backdrop")).toBeNull();
  await act(async () => document.documentElement.classList.add("dark"));
  expect(queryByTestId("backdrop")).toBeNull();
});
