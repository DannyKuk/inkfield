import { apiBaseUrl, type Question } from "@/lib/api";

// What the dialog reads from a question, in one place. Fields the server does not send are left out.
export type QuestionKind = "letters" | "area" | "choice";

export const LETTERS = ["A", "B", "X"] as const;
export type Mark = (typeof LETTERS)[number] | "other";

export interface Candidate {
  id: string;
  /** The picture of the cutout. */
  image: string;
  /** What the reader made of it, if it did. */
  read: Mark | null;
}

export interface Area {
  /** The outline in metres. */
  polygon: [number, number][];
  areaM2?: number;
}

/** Letters when every option is a cutout picture, area for block-or-room, else a plain choice. */
export function questionKind(question: Question): QuestionKind {
  const ids = question.options.map((option) => option.id);
  if (ids.includes("block") && ids.includes("room")) return "area";
  if (question.options.length > 0 && question.options.every((o) => typeof o.image === "string")) {
    return "letters";
  }
  return "choice";
}

export function candidates(question: Question): Candidate[] {
  return question.options.map((option) => ({
    id: option.id,
    image: String(option.image ?? ""),
    read: asMark(option.read),
  }));
}

function asMark(value: unknown): Mark | null {
  const upper = typeof value === "string" ? value.toUpperCase() : "";
  if ((LETTERS as readonly string[]).includes(upper)) return upper as Mark;
  return typeof value === "string" && value.toLowerCase() === "other" ? "other" : null;
}

/** The letters not marked exactly once and the ones marked more than once. */
export function letterProblems(marks: Record<string, Mark | undefined>) {
  const count = (letter: Mark) => Object.values(marks).filter((mark) => mark === letter).length;
  return {
    missing: LETTERS.filter((letter) => count(letter) === 0),
    extra: LETTERS.filter((letter) => count(letter) > 1),
  };
}

/** The answer string for a letter question: the mark of every cutout, as JSON keyed by option id. */
export function encodeLetterAnswer(marks: Record<string, Mark | undefined>): string {
  return JSON.stringify(marks);
}

/** The outline of the area a block-or-room question is about, if the server sent one. */
export function areaOf(question: Question): Area | null {
  const area = (question as unknown as Record<string, unknown>).area;
  const polygon = (area as { polygon?: unknown } | undefined)?.polygon;
  if (!Array.isArray(polygon) || polygon.length < 3) return null;
  const points = polygon.filter(
    (p): p is [number, number] =>
      Array.isArray(p) && typeof p[0] === "number" && typeof p[1] === "number",
  );
  if (points.length !== polygon.length) return null;
  const areaM2 = (area as { area_m2?: unknown }).area_m2;
  return { polygon: points, areaM2: typeof areaM2 === "number" ? areaM2 : undefined };
}

/** The picture the server sent for the whole question (the area cropped from the sketch), if any. */
export function questionImage(question: Question): string | null {
  const image = (question as unknown as Record<string, unknown>).image;
  return typeof image === "string" && image ? image : null;
}

/** The reader's lean for a block-or-room question; only a hint to show. */
export function suggestion(question: Question): "block" | "room" | null {
  const value = (question as unknown as Record<string, unknown>).suggestion;
  return value === "block" || value === "room" ? value : null;
}

/** A picture address the browser can load: pictures the server serves come with a leading slash. */
export function imageSrc(src: string): string {
  return src.startsWith("/") ? `${apiBaseUrl().replace(/\/+$/, "")}${src}` : src;
}
