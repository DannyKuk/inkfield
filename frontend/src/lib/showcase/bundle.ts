import type { Check, FixRoundQuestion, Playtest, RunVersion, Scene } from "@/lib/api";
import type { Layout } from "@/lib/layout";

/** One layout version of a saved run with what was measured on it; fields as the run API sends them. */
export interface ShowcaseStep extends RunVersion {
  layout: Layout;
  check: Check | null;
  playtest: Playtest | null;
}

/** A recorded fix-round question and the option the user approved ("skip" when they skipped). */
export interface ShowcaseDecision {
  round: number;
  question: FixRoundQuestion;
  answer: string;
}

/** One saved run as static data: `bundle.json` plus the files it names, all relative to its folder. */
export interface ShowcaseBundle {
  format: "inkfield-showcase-run";
  version: 1;
  id: string;
  title: string;
  /** Day the run was saved, YYYY-MM-DD. */
  recorded: string;
  /** Where the run came from, in plain words. */
  source: string;
  /** The sketch image, metadata stripped; null for a drawn map. */
  sketch: string | null;
  /** Model spend of the real run. */
  cost_usd: number;
  /** Oldest first; the last is the final map. */
  steps: ShowcaseStep[];
  decisions: ShowcaseDecision[];
  /** Theme files are relative `.glb` and preview paths; null when no scene was saved. */
  scene: Scene | null;
}

export interface BundleProblem {
  rule: string;
  /** JSON path; never the matched text. */
  where: string;
}

const ABSOLUTE = /^(\/[A-Za-z0-9._-]|~\/|[A-Za-z]:[\\/]|\\\\)/;
// Inside a string: a POSIX path with two segments or a well-known root, a drive path, a file link.
const INLINE_PATH =
  /(?<![\w.:/)\]-])\/([\w.-]+\/[\w.-]|(Users|home|tmp|var|private|opt|Volumes|etc|usr|srv|mnt|root|Applications|Library)\b)|\b[A-Za-z]:[\\/]|file:\/\//i;
// Home folders name the user, so they fail wherever they appear.
const HOME = /(\/Users\/|\/home\/|[A-Za-z]:\\Users\\)/i;
const KEY = /(sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|eyJ[A-Za-z0-9_-]{20,}\.)/;
const EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/;
const URL = /\bhttps?:\/\//i;
const SECRET_FIELD = /(api_?key|secret|token|password|e_?mail|user_?name)/i;

/** Strings in a bundle that look like an absolute path, a key, an email or a link. */
export function scanStrings(value: unknown, where = "$", found: BundleProblem[] = []): BundleProblem[] {
  if (typeof value === "string") {
    if (ABSOLUTE.test(value) || INLINE_PATH.test(value) || HOME.test(value)) found.push({ rule: "absolute-path", where });
    if (KEY.test(value)) found.push({ rule: "key", where });
    if (EMAIL.test(value)) found.push({ rule: "email", where });
    if (URL.test(value)) found.push({ rule: "link", where });
  } else if (Array.isArray(value)) {
    value.forEach((item, i) => scanStrings(item, `${where}[${i}]`, found));
  } else if (value && typeof value === "object") {
    for (const [key, item] of Object.entries(value)) {
      if (SECRET_FIELD.test(key)) found.push({ rule: "personal-field", where: `${where}.${key}` });
      scanStrings(item, `${where}.${key}`, found);
    }
  }
  return found;
}

/** The files a bundle names with the JSON path that names each. */
function namedFiles(bundle: ShowcaseBundle): { file: string; where: string }[] {
  const named = bundle.sketch ? [{ file: bundle.sketch, where: "$.sketch" }] : [];
  (bundle.scene?.themes ?? []).forEach((theme, i) => {
    named.push({ file: theme.glb, where: `$.scene.themes[${i}].glb` }, { file: theme.preview, where: `$.scene.themes[${i}].preview` });
  });
  return named;
}

/** The files a bundle names, relative to its folder. */
export function bundleFiles(bundle: ShowcaseBundle): string[] {
  return namedFiles(bundle).map(({ file }) => file);
}

const SAFE_FILE = /^(?!.*\.\.)[A-Za-z0-9_-][A-Za-z0-9_./-]*\.(png|glb|json)$/;

/** What is wrong with a parsed `bundle.json`; empty when it may be published. */
export function bundleProblems(bundle: ShowcaseBundle, exists: (file: string) => boolean): BundleProblem[] {
  const found: BundleProblem[] = [];
  if (bundle.format !== "inkfield-showcase-run" || bundle.version !== 1) found.push({ rule: "format", where: "$.format" });
  if (!bundle.steps?.length) found.push({ rule: "no-steps", where: "$.steps" });
  for (const { file, where } of namedFiles(bundle)) {
    if (!SAFE_FILE.test(file)) found.push({ rule: "file-name", where });
    else if (!exists(file)) found.push({ rule: "missing-file", where });
  }
  return [...found, ...scanStrings(bundle)];
}

const PNG_SIGNATURE = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a];
const PNG_META = new Set(["tEXt", "iTXt", "zTXt", "eXIf"]);

/** A PNG's metadata chunks (text and EXIF, which can carry GPS or a name); empty for a clean image. */
export function pngMetadata(bytes: Uint8Array): string[] {
  if (!PNG_SIGNATURE.every((b, i) => bytes[i] === b)) return ["not-png"];
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const found: string[] = [];
  for (let at = 8; at + 8 <= bytes.length; ) {
    const length = view.getUint32(at);
    const type = String.fromCharCode(...bytes.subarray(at + 4, at + 8));
    if (PNG_META.has(type)) found.push(type);
    at += 12 + length;
  }
  return found;
}

/** The JSON part of a `.glb`, where paths or names would sit; null when the file is not a glb. */
export function glbJson(bytes: Uint8Array): unknown {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  // "glTF" magic, then the first chunk must be JSON ("JSON" as a little-endian uint32).
  if (bytes.length < 20 || view.getUint32(0, true) !== 0x46546c67 || view.getUint32(16, true) !== 0x4e4f534a) return null;
  const length = view.getUint32(12, true);
  return JSON.parse(new TextDecoder().decode(bytes.subarray(20, 20 + length)));
}
