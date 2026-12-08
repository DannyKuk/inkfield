import { apiBaseUrl, isSuggestionsQuestion, type Question } from "@/lib/api";
import { cardsReady, openingsReady } from "@/lib/fix-round";

// What the dialog reads from a question, in one place. Every reader is total: a field that is
// missing or the wrong type gives a default, never an exception.
export type QuestionKind = "letters" | "letter_wall" | "area" | "outside" | "writing" | "fix_round" | "openings" | "suggestions" | "choice";

export const LETTERS = ["A", "B", "X"] as const;
export type Mark = (typeof LETTERS)[number] | "other";

export interface Candidate {
  id: string;
  /** The picture of the cutout. */
  image: string;
  /** The sketch round the mark with the mark boxed; empty when the server sent none. */
  contextImage: string;
  /** What the reader made of it, if it did. */
  read: Mark | null;
  /** A small drawing the map would lose unless it is one of the letters. */
  lost: boolean;
  /** Where the mark sits on the map in metres, when the server sent it. */
  at: Point | null;
  /** The mark's size on the map in metres. */
  radius: number;
}

type Point = [number, number];
type Segment = [Point, Point];

export interface Area {
  /** The outline in metres. */
  polygon: Point[];
  areaM2?: number;
  /** Where the outline is taken to run across a gap, drawn dashed. */
  gaps: Segment[];
  /** Drawn walls round the area, for context. */
  walls: Segment[];
  /** Other areas to outline beside it: the ground answered "outside" when answers clash. */
  others?: { polygon: Point[]; areaM2?: number; label?: string }[];
}

type Loose = Record<string, unknown>;
const asRecord = (value: unknown): Loose => (value && typeof value === "object" ? (value as Loose) : {});
const asString = (value: unknown): string => (typeof value === "string" ? value : "");

/** The question with every field it promises, so the dialog never meets a missing one. */
export function normalizeQuestion(raw: unknown): Question {
  const q = asRecord(raw);
  const options = (Array.isArray(q.options) ? q.options : [])
    .map(asRecord)
    .filter((option) => asString(option.id))
    .map((option) => ({ ...option, id: asString(option.id), label: asString(option.label) || asString(option.id) }));
  return { ...q, interrupt_id: asString(q.interrupt_id), round: Number(q.round) || 0, question: asString(q.question), options, skip: asString(q.skip) };
}

/** The id that answers "none of these", or null when the server offers none. */
export function skipId(question: Question): string | null {
  return question.skip || null;
}

/** The server's `kind` when it sends one, else a guess from the options. */
export function questionKind(question: Question): QuestionKind {
  const kind = asRecord(question).kind;
  const options = Array.isArray(question.options) ? question.options : [];
  if (kind === "letters" && options.length > 0) return "letters";
  if (kind === "letter_wall" && options.length > 0) return "letter_wall";
  if (kind === "block_or_room") return "area";
  if (kind === "outside" || kind === "outside_clash") return "outside";
  if (kind === "writing" && options.length > 0) return "writing";
  // Cards need both maps and the numbers; a question without them still works as plain choices.
  if (kind === "fix_round" && cardsReady(asRecord(question))) return "fix_round";
  if (kind === "openings" && openingsReady(asRecord(question))) return "openings";
  if (isSuggestionsQuestion(question) && options.length > 0) return "suggestions";
  const ids = options.map((option) => option?.id);
  if (ids.includes("block") && ids.includes("room")) return "area";
  if (options.length > 0 && options.every((o) => typeof o?.image === "string" && o.image !== "")) {
    return "letters";
  }
  return "choice";
}

/** Fix rounds and the Openings step show cards; they open in a wide dialog that can be hidden. */
export function hasCards(question: Question): boolean {
  const kind = questionKind(question);
  return kind === "fix_round" || kind === "openings";
}

export function candidates(question: Question): Candidate[] {
  return (Array.isArray(question.options) ? question.options : []).map((option) => ({
    id: option.id,
    image: asString(option.image),
    contextImage: asString(option.context_image),
    read: asMark(option.read),
    lost: option.lost === true,
    at: isPoint(option.position) ? [option.position[0], option.position[1]] : null,
    radius: typeof option.radius === "number" && option.radius > 0 ? option.radius : 0,
  }));
}

/** The reading's walls and sheet size in metres, for the "on the map" picture; null when the server sent no sheet. */
export function letterMap(question: Question): { size: Point; walls: Segment[] } | null {
  const raw = asRecord(question);
  const size = raw.size_m;
  if (!isPoint(size) || size[0] <= 0 || size[1] <= 0) return null;
  return { size: [size[0], size[1]], walls: segments(raw.walls) };
}

function asMark(value: unknown): Mark | null {
  const text = asString(value);
  if ((LETTERS as readonly string[]).includes(text.toUpperCase())) return text.toUpperCase() as Mark;
  return text.toLowerCase() === "other" ? "other" : null;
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

/** Per letter mark: just the letter, or keep the wall drawn under it. */
export type WallPick = "letter" | "keep";

export interface LetterMark {
  id: string;
  letter: string;
  image: string;
  /** The sketch round the mark with the mark boxed; empty when the server sent none. */
  contextImage: string;
  /** Skipping keeps this mark's wall: it is much bigger than the other two letters. */
  skipKeeps: boolean;
}

export function letterMarks(question: Question): LetterMark[] {
  return (Array.isArray(question.options) ? question.options : []).map((option) => ({
    id: option.id,
    letter: asString(option.label) || option.id,
    image: asString(option.image),
    contextImage: asString(option.context_image),
    skipKeeps: option.skip_keeps === true,
  }));
}

/** The answer string for a letter-wall question: the pick of every mark, as JSON keyed by option id. */
export function encodeWallAnswer(picks: Record<string, WallPick>): string {
  return JSON.stringify(picks);
}

const isPoint = (p: unknown): p is Point =>
  Array.isArray(p) && typeof p[0] === "number" && typeof p[1] === "number";

// Line segments; a malformed one is left out, so the area still draws.
function segments(value: unknown): Segment[] {
  if (!Array.isArray(value)) return [];
  return value.filter((s): s is Segment => Array.isArray(s) && isPoint(s[0]) && isPoint(s[1]));
}

function parseArea(value: unknown): Area | null {
  const area = asRecord(value);
  const polygon = area.polygon;
  if (!Array.isArray(polygon) || polygon.length < 3) return null;
  const points = polygon.filter(isPoint);
  if (points.length !== polygon.length) return null;
  const areaM2 = area.area_m2;
  const others = (Array.isArray(area.others) ? area.others : []).map(asRecord).flatMap((other) => {
    const outline = other.polygon;
    if (!Array.isArray(outline) || outline.length < 3 || !outline.every(isPoint)) return [];
    const m2 = other.area_m2;
    const label = asString(other.label) || undefined; // the server's, so it reads as the buttons do
    return [{ polygon: outline as Point[], areaM2: typeof m2 === "number" ? m2 : undefined, label }];
  });
  return {
    polygon: points,
    areaM2: typeof areaM2 === "number" ? areaM2 : undefined,
    gaps: segments(area.gaps),
    walls: segments(area.walls),
    ...(others.length > 0 && { others }),
  };
}

/** The server's note under a question's title, if any. */
export function questionNote(question: Question): string | null {
  const note = asRecord(question).note;
  return typeof note === "string" && note ? note : null;
}

/** The outline of the area a block-or-room or outside question is about: on the question or its options. */
export function areaOf(question: Question): Area | null {
  const found = [asRecord(question).area, ...(question.options ?? []).map((o) => o?.area)];
  for (const value of found) {
    const area = parseArea(value);
    if (area) return area;
  }
  return null;
}

/** The picture the server sent for the whole question (the area cropped from the sketch), if any. */
export function questionImage(question: Question): string | null {
  const image = asRecord(question).image;
  return typeof image === "string" && image ? image : null;
}

/** The reader's lean for a block-or-room question; only a hint to show. */
export function suggestion(question: Question): "block" | "room" | null {
  const values = [asRecord(question).suggestion, ...(question.options ?? []).map((o) => o?.suggestion)];
  return values.find((v): v is "block" | "room" => v === "block" || v === "room") ?? null;
}

/** A picture address the browser can load: pictures the server serves come with a leading slash. */
export function imageSrc(src: string): string {
  return src.startsWith("/") ? `${apiBaseUrl().replace(/\/+$/, "")}${src}` : src;
}
