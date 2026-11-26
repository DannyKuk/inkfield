import type { Layout } from "@/lib/layout";

export type RunStatus = "queued" | "running" | "waiting" | "done" | "stalled" | "failed";

export interface QuestionOption {
  id: string;
  label: string;
  [extra: string]: unknown;
}

export interface Question {
  interrupt_id: string;
  round: number;
  question: string;
  options: QuestionOption[];
  skip: string;
}

export interface RunVersion {
  version: number;
  stage: string;
  note: string;
}

export interface Run {
  id: string;
  created: string;
  updated: string;
  status: RunStatus;
  stage: string | null;
  cost_usd: number;
  error: string | null;
  question: Question | null;
  layout: Layout | null;
  versions: RunVersion[];
}

/** One event of a run; `id` is missing on the closing events the server makes up for idle runs. */
export type RunEvent = { id?: number } & (
  | { event: "stage_started"; data: { stage: string } }
  | { event: "progress"; data: { stage: string; progress: number } }
  | { event: "stage_finished"; data: { stage: string } }
  | { event: "question"; data: Question }
  | { event: "finished"; data: { status: RunStatus; cost_usd: number } }
  | { event: "error"; data: { stage: string | null; message: string } }
);

export const EVENT_NAMES = [
  "stage_started",
  "progress",
  "stage_finished",
  "question",
  "finished",
  "error",
] as const satisfies readonly RunEvent["event"][];

export interface ErrorDetail {
  loc: string[];
  message: string;
  type: string;
}

/** Any failed call: the server's error body, or `network_error` / `http_error` when it sent none. */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly details: ErrorDetail[] = [],
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export const DEFAULT_API_URL = "http://localhost:8000";

export function apiBaseUrl(): string {
  return process.env.NEXT_PUBLIC_API_URL || DEFAULT_API_URL;
}

export interface ApiOptions {
  baseUrl?: string;
  fetch?: typeof fetch;
}

export function createApi({ baseUrl = apiBaseUrl(), fetch: fetchFn }: ApiOptions = {}) {
  const root = baseUrl.replace(/\/+$/, "");

  async function call<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response;
    try {
      response = await (fetchFn ?? fetch)(`${root}${path}`, init);
    } catch {
      throw new ApiError(0, "network_error", "the server could not be reached");
    }
    if (response.ok) return (await response.json()) as T;
    throw await errorFrom(response);
  }

  const post = <T>(path: string, body: BodyInit, headers?: HeadersInit) =>
    call<T>(path, { method: "POST", body, headers });

  return {
    baseUrl: root,
    /** Starts a run from a sketch photo; the server strips its metadata. */
    createRunFromImage: (image: Blob) => {
      const form = new FormData();
      form.append("image", image);
      return post<Run>("/runs", form); // no Content-Type: the browser adds the multipart boundary
    },
    createRunFromLayout: (layout: Layout) =>
      post<Run>("/runs", JSON.stringify({ layout }), { "Content-Type": "application/json" }),
    getRun: (id: string) => call<Run>(`/runs/${encodeURIComponent(id)}`),
    answerRun: (id: string, interruptId: string, answer: string) =>
      post<Run>(
        `/runs/${encodeURIComponent(id)}/answer`,
        JSON.stringify({ interrupt_id: interruptId, answer }),
        { "Content-Type": "application/json" },
      ),
    eventsUrl: (id: string) => `${root}/runs/${encodeURIComponent(id)}/events`,
  };
}

export type Api = ReturnType<typeof createApi>;

async function errorFrom(response: Response): Promise<ApiError> {
  try {
    const { error } = await response.json();
    if (typeof error?.code === "string" && typeof error?.message === "string") {
      return new ApiError(response.status, error.code, error.message, error.details);
    }
  } catch {
    // not JSON (a proxy's error page, say): fall through
  }
  return new ApiError(response.status, "http_error", response.statusText || "request failed");
}
