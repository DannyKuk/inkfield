/* Generated from the layout JSON Schema by `npm run gen:layout-types`. Do not edit. */

export interface Layout {
  version: 1;
  /**
   * @minItems 2
   * @maxItems 2
   */
  size_m: [number, number];
  walls: Wall[];
  covers: Cover[];
  markers: Markers;
  theme?: string | null;
  outside?: [number, number][];
}
/**
 * A straight wall segment from a to b (0.4 m thick, 3.5 m high when built).
 */
export interface Wall {
  /**
   * @minItems 2
   * @maxItems 2
   */
  a: [number, number];
  /**
   * @minItems 2
   * @maxItems 2
   */
  b: [number, number];
}
/**
 * A closed cover shape (polygon), low or full height.
 */
export interface Cover {
  /**
   * @minItems 3
   */
  points: [[number, number], [number, number], [number, number], ...[number, number][]];
  height: "low" | "full";
  /**
   * An approved fence: the scene builds a railing; rules and bots see low cover.
   */
  fence?: boolean;
}
/**
 * Exactly one of each: the keys are required and each holds a single point.
 */
export interface Markers {
  /**
   * @minItems 2
   * @maxItems 2
   */
  spawn_a: [number, number];
  /**
   * @minItems 2
   * @maxItems 2
   */
  spawn_b: [number, number];
  /**
   * @minItems 2
   * @maxItems 2
   */
  objective: [number, number];
}
