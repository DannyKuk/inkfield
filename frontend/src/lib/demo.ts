/** The public demo shows saved runs only; the build sets it (NEXT_PUBLIC_DEMO=on). */
export function isDemo(): boolean {
  return process.env.NEXT_PUBLIC_DEMO === "on";
}

/** Reads "<this> to edit the map." where the editor says why it is locked. */
export const DEMO_LOCK = "This is a demo: run the app yourself";

/** One saved run the demo ships with. */
export interface DemoRun {
  id: string;
  title: string;
  note: string;
}
