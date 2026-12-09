// The 3D view: the ink model of each step's saved map, then the themed scene; loaded only when the panel is near.
import {
  ACESFilmicToneMapping,
  Box3,
  Color,
  DirectionalLight,
  Group,
  HemisphereLight,
  PerspectiveCamera,
  Scene,
  Spherical,
  Vector3,
  WebGLRenderer,
  type Object3D,
} from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import type { BotRound, Layout, Point } from "./data.ts";
import { buildChange, buildInkModel, buildMarkLines, disposeModel, readPalette } from "./ink.ts";
import type { Marks } from "./marks.ts";
import { buildRoundOverlay, type RoundOverlay } from "./round-overlay.ts";
import { motionFor } from "./motion.ts";
import type { View } from "./steps.ts";

export type SceneStatus = "loading" | "ready" | "failed";

export interface Viewer {
  show(view: View): void;
  /** Starts loading a themed scene before its step. */
  preload(glb: string): void;
  /** On screen or not: nothing is drawn while off screen. */
  setVisible(visible: boolean): void;
  setReducedMotion(reduced: boolean): void;
  /** Turns the model around its middle, in degrees. */
  turn(degrees: number): void;
  /** Rebuilds the ink model in the page's current colours. */
  repaint(): void;
  /** Plays a bot round on the ink model of its map; null takes it off and frees it. Again with the same round: draws it at its time now. */
  watch(feed: RoundFeed | null): void;
  /** Marks the failing rules' places on the ink model; null takes them off. */
  marks(marks: Marks | null): void;
  dispose(): void;
}

export interface RoundFeed {
  round: BotRound;
  /** Seconds into the round to draw now. */
  time(): number;
  /** The round's time moves now, so it is drawn every frame. */
  moving(): boolean;
}

export interface ViewerOptions {
  maps: Record<string, Layout>;
  /** Where the scene files are, ending in a slash. */
  base: string;
  reducedMotion: boolean;
  dark: () => boolean;
  onScene?: (glb: string, status: SceneStatus) => void;
}

const FOV_DEG = 40;
const TILT = 0.95; // radians from straight down
const PIN_TOP_M = 6;
const NIGHT_SKY = "#26354d";

/** The drawn part of the maps (walls, cover, markers), which the camera keeps in view; the paper around it may leave the frame. */
function contentBox(layouts: Layout[]): Box3 {
  const box = new Box3();
  const add = ([x, y]: readonly number[]) => {
    box.expandByPoint(new Vector3(x, 0, y));
    box.expandByPoint(new Vector3(x, PIN_TOP_M, y));
  };
  for (const layout of layouts) {
    layout.walls.forEach((w) => [w.a, w.b].forEach(add));
    layout.covers.forEach((c) => c.points.forEach(add));
    Object.values(layout.markers).forEach(add);
  }
  if (box.isEmpty()) box.set(new Vector3(0, 0, 0), new Vector3(80, PIN_TOP_M, 60));
  return box;
}

// The industrial look as the app lights it, light and dark.
const LIGHTS = {
  light: { sky: "#e4ecf6", ground: "#7d766a", hemi: 0.9, sun: "#fff1dc", sunIntensity: 2.2 },
  dark: { sky: "#5f78a6", ground: "#2a2a30", hemi: 1.1, sun: "#a9bdf0", sunIntensity: 1.6 },
};

/** Throws when the browser has no WebGL; the panel then plays its steps without the model. */
export function createViewer(host: HTMLElement, options: ViewerOptions): Viewer {
  const renderer = new WebGLRenderer({ antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(2, window.devicePixelRatio || 1));
  renderer.toneMapping = ACESFilmicToneMapping;
  const canvas = renderer.domElement;
  canvas.setAttribute("aria-hidden", "true");
  host.appendChild(canvas);

  const scene = new Scene();
  const camera = new PerspectiveCamera(FOV_DEG, 1, 0.1, 2000);
  const hemi = new HemisphereLight();
  const sun = new DirectionalLight();
  // In the scene the target's matrix updates, so the sun aims at the map centre, not the origin.
  scene.add(hemi, sun, sun.target);
  const controls = new OrbitControls(camera, canvas);
  controls.enablePan = false;
  controls.enableZoom = false;
  controls.minPolarAngle = 0.35;
  controls.maxPolarAngle = 1.25;
  // A vertical swipe scrolls the page; a sideways drag turns the model.
  canvas.style.touchAction = "pan-y";

  let maps = options.maps;
  let motion = motionFor(options.reducedMotion);
  let visible = false;
  let frame = 0;
  let want: View | null = null;
  let shownKey = "";
  let ink: Group | null = null;
  let feed: RoundFeed | null = null;
  let marks: Marks | null = null;
  let markLines: Group | null = null;
  let dots: { el: HTMLElement; at: Point }[] = [];
  const spot = new Vector3();
  const layer = document.createElement("div");
  layer.className = "replay-marks";
  layer.setAttribute("aria-hidden", "true");
  host.appendChild(layer);
  let overlay: RoundOverlay | null = null;
  const scenes = new Map<string, Promise<Object3D>>();
  const loader = new GLTFLoader();
  const sky = new Color();

  const box = contentBox(Object.values(maps));
  const target = box.getCenter(new Vector3()).setY(0);
  controls.target.copy(target);
  const spherical = new Spherical(1, TILT, 0);
  const probe = new PerspectiveCamera(FOV_DEG, 1, 0.1, 2000);
  const corner = new Vector3();

  // Whether the drawn part of the map fits in view from this far, at this tilt, turned any way.
  function fitsAt(radius: number): boolean {
    for (let turn = 0; turn < 12; turn++) {
      probe.position.setFromSpherical(new Spherical(radius, TILT, (turn / 12) * Math.PI * 2)).add(target);
      probe.lookAt(target);
      probe.updateMatrixWorld();
      for (const x of [box.min.x, box.max.x])
        for (const y of [box.min.y, box.max.y])
          for (const z of [box.min.z, box.max.z]) {
            corner.set(x, y, z).project(probe);
            if (Math.abs(corner.x) > 0.94 || Math.abs(corner.y) > 0.9) return false;
          }
    }
    return true;
  }

  function fit() {
    const w = Math.max(1, host.clientWidth);
    const h = Math.max(1, host.clientHeight);
    renderer.setSize(w, h, false);
    camera.aspect = probe.aspect = w / h;
    camera.updateProjectionMatrix();
    probe.updateProjectionMatrix();
    let radius = 20;
    while (!fitsAt(radius) && radius < 1000) radius *= 1.04;
    spherical.setFromVector3(camera.position.clone().sub(target));
    if (!Number.isFinite(spherical.theta)) spherical.set(radius, TILT, 0);
    spherical.radius = radius;
    camera.position.setFromSpherical(spherical).add(target);
    controls.update();
    draw();
  }

  function applyMotion() {
    controls.autoRotate = motion.autoRotate;
    controls.autoRotateSpeed = motion.autoRotateSpeed;
    controls.enableDamping = motion.damping;
    loop();
  }

  const draw = () => {
    if (!want || want.kind === "photo") return;
    if (overlay && feed) overlay.update(feed.time());
    renderer.render(scene, camera);
    placeDots();
  };

  // The numbered dots are page elements over the canvas, as in the app: crisp and readable at any turn.
  function placeDots() {
    const [w, h] = [host.clientWidth, host.clientHeight];
    for (const { el, at } of dots) {
      spot.set(at[0], 0.05, at[1]).project(camera);
      el.style.transform = `translate(${((spot.x + 1) / 2) * w}px, ${((1 - spot.y) / 2) * h}px) translate(-50%, -50%)`;
      el.hidden = spot.z > 1;
    }
  }
  // A frame loop only while seen and moving on its own; otherwise a frame per change.
  function loop() {
    cancelAnimationFrame(frame);
    frame = 0;
    if (!visible || !(motion.autoRotate || motion.damping || feed?.moving())) return draw();
    const tick = () => {
      controls.update();
      draw();
      frame = requestAnimationFrame(tick);
    };
    tick();
  }
  controls.addEventListener("change", () => {
    if (!frame) draw();
  });

  function lights(dark: boolean) {
    const look = dark ? LIGHTS.dark : LIGHTS.light;
    hemi.color.set(look.sky);
    hemi.groundColor.set(look.ground);
    hemi.intensity = look.hemi;
    sun.color.set(look.sun);
    sun.intensity = look.sunIntensity;
    sun.position.set(target.x + 40, 70, target.z + 35);
    sun.target.position.copy(target);
  }

  function loadScene(glb: string): Promise<Object3D> {
    let found = scenes.get(glb);
    if (!found) {
      options.onScene?.(glb, "loading");
      found = loader.loadAsync(options.base + glb).then((gltf) => {
        gltf.scene.traverse((node) => {
          if (node.name.endsWith("-colonly")) node.visible = false;
        });
        options.onScene?.(glb, "ready");
        return gltf.scene;
      });
      found.catch(() => {
        scenes.delete(glb);
        options.onScene?.(glb, "failed");
      });
      scenes.set(glb, found);
    }
    return found;
  }

  function clear() {
    scene.background = null;
    for (const child of [...scene.children]) if (child !== hemi && child !== sun && child !== sun.target) scene.remove(child);
    if (ink) disposeModel(ink);
    ink = null;
    if (overlay) disposeModel(overlay.group);
    overlay = null;
    dropMarks();
  }

  function dropMarks() {
    if (markLines) {
      scene.remove(markLines);
      disposeModel(markLines);
    }
    markLines = null;
    layer.replaceChildren();
    dots = [];
  }

  // The failing rules' marks go on the ink model only.
  function attachMarks() {
    dropMarks();
    if (!marks || want?.kind !== "ink" || !ink) return;
    markLines = buildMarkLines(marks, readPalette(host));
    scene.add(markLines);
    dots = marks.dots.map((dot) => {
      const el = document.createElement("span");
      el.className = "replay-mark";
      el.dataset.kind = dot.kind;
      el.textContent = String(dot.id);
      layer.append(el);
      return { el, at: dot.at };
    });
  }

  // The round goes on the ink model of the map it was played on, and nowhere else.
  function attachRound() {
    if (overlay) {
      scene.remove(overlay.group);
      disposeModel(overlay.group);
      overlay = null;
    }
    if (!feed || want?.kind !== "ink" || want.map !== feed.round.map || !ink) return;
    overlay = buildRoundOverlay(feed.round, readPalette(host), maps[want.map].markers.objective);
    scene.add(overlay.group);
  }

  function render(view: View, force = false) {
    want = view;
    const key = view.kind === "photo" ? "photo" : view.kind === "ink" ? `ink:${view.map}:${view.before ?? ""}` : `scene:${view.glb}`;
    if (key === shownKey && !force) return;
    if (view.kind === "photo") {
      clear();
      shownKey = key;
      return;
    }
    if (view.kind === "ink") {
      clear();
      shownKey = key;
      const palette = readPalette(host);
      ink = buildInkModel(maps[view.map], palette);
      if (view.before) ink.add(buildChange(maps[view.before], maps[view.map], palette));
      scene.add(ink);
      attachRound();
      attachMarks();
      draw();
      return;
    }
    void loadScene(view.glb).then(
      (model) => {
        // A later step or Play again may have moved on while the file loaded.
        if (want !== view) return;
        clear();
        shownKey = key;
        lights(options.dark());
        // The run's sky by day; the blueprint page gets the night horizon.
        scene.background = sky.set(options.dark() ? NIGHT_SKY : view.sky);
        scene.add(model);
        draw();
      },
      () => undefined,
    );
  }

  const resize = new ResizeObserver(fit);
  resize.observe(host);
  camera.position.setFromSpherical(spherical).add(target);
  fit();
  applyMotion();

  return {
    show: (view) => render(view),
    preload: (glb) => void loadScene(glb).catch(() => undefined),
    setVisible(next) {
      visible = next;
      loop();
    },
    setReducedMotion(reduced) {
      motion = motionFor(reduced);
      applyMotion();
    },
    turn(degrees) {
      spherical.setFromVector3(camera.position.clone().sub(target));
      spherical.theta += (degrees * Math.PI) / 180;
      camera.position.setFromSpherical(spherical).add(target);
      controls.update();
      draw();
    },
    repaint() {
      if (want) render(want, true);
    },
    marks(next) {
      if (next !== marks) {
        marks = next;
        attachMarks();
      }
      draw();
    },
    watch(next) {
      const same = next?.round === feed?.round;
      feed = next;
      if (!same) attachRound();
      loop();
    },
    dispose() {
      cancelAnimationFrame(frame);
      resize.disconnect();
      controls.dispose();
      feed = null;
      marks = null;
      clear();
      renderer.dispose();
      canvas.remove();
      layer.remove();
      maps = {};
    },
  };
}
