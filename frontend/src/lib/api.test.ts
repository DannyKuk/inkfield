import { expect, test, vi } from "vitest";
import { ApiError, createApi, isFixRoundQuestion, type Run } from "@/lib/api";
import type { Layout } from "@/lib/layout";

const run: Run = {
  id: "abc123",
  created: "2026-11-26T10:00:00+00:00",
  updated: "2026-11-26T10:00:01+00:00",
  status: "running",
  stage: null,
  cost_usd: 0,
  error: null,
  question: null,
  layout: null,
  versions: [],
  stages: [],
  fix_rounds: "stub",
  model_mode: "live",
};

function stubApi(respond: () => Response | Promise<Response>) {
  const fetchMock = vi.fn<typeof fetch>(async () => respond());
  return { fetchMock, api: createApi({ baseUrl: "http://api.test/", fetch: fetchMock }) };
}

const json = (body: unknown, status = 200) => Response.json(body, { status });

test("createRunFromLayout posts the layout as JSON and returns the run", async () => {
  const { api, fetchMock } = stubApi(() => json(run, 202));
  const layout = { size_m: [20, 10] } as unknown as Layout;
  expect(await api.createRunFromLayout(layout)).toEqual(run);

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("http://api.test/runs");
  expect(init?.method).toBe("POST");
  expect(init?.headers).toEqual({ "Content-Type": "application/json" });
  expect(JSON.parse(init?.body as string)).toEqual({ layout });
});

test("createRunFromImage posts a form with the file in the field 'image'", async () => {
  const { api, fetchMock } = stubApi(() => json(run, 202));
  const file = new File(["png bytes"], "sketch.png", { type: "image/png" });
  await api.createRunFromImage(file);

  const init = fetchMock.mock.calls[0][1];
  const body = init?.body as FormData;
  expect(body).toBeInstanceOf(FormData);
  expect((body.get("image") as File).name).toBe("sketch.png");
  expect(init?.headers).toBeUndefined(); // the browser sets the multipart boundary
});

test("getRun reads one run", async () => {
  const { api, fetchMock } = stubApi(() => json(run));
  expect(await api.getRun("abc123")).toEqual(run);
  expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/runs/abc123");
  expect(fetchMock.mock.calls[0][1]).toBeUndefined();
});

test("answerRun sends the interrupt id and the answer", async () => {
  const { api, fetchMock } = stubApi(() => json(run, 202));
  await api.answerRun("abc123", "int-1", "move_spawn_b");

  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("http://api.test/runs/abc123/answer");
  expect(JSON.parse(init?.body as string)).toEqual({
    interrupt_id: "int-1",
    answer: "move_spawn_b",
  });
});

test("eventsUrl is the stream of one run", () => {
  expect(createApi({ baseUrl: "http://api.test" }).eventsUrl("a b")).toBe(
    "http://api.test/runs/a%20b/events",
  );
});

test("an error body becomes an ApiError with code, message and details", async () => {
  const details = [{ loc: ["body", "layout"], message: "field required", type: "missing" }];
  const { api } = stubApi(() =>
    json({ error: { code: "validation_error", message: "the request is not valid", details } }, 422),
  );
  const error = await api.getRun("x").catch((e: unknown) => e);
  expect(error).toBeInstanceOf(ApiError);
  expect(error).toMatchObject({
    status: 422,
    code: "validation_error",
    message: "the request is not valid",
    details,
  });
});

test("a 409 keeps the server's code so the UI can tell a stale answer", async () => {
  const { api } = stubApi(() =>
    json({ error: { code: "conflict", message: "answer is for a question that is no longer pending" } }, 409),
  );
  await expect(api.answerRun("x", "old", "skip")).rejects.toMatchObject({
    status: 409,
    code: "conflict",
    details: [],
  });
});

test("an answer that is not JSON is an http_error, a failed fetch a network_error", async () => {
  const proxy = stubApi(() => new Response("<html>Bad gateway</html>", { status: 502 }));
  await expect(proxy.api.getRun("x")).rejects.toMatchObject({ status: 502, code: "http_error" });

  const down = stubApi(() => Promise.reject(new TypeError("Failed to fetch")));
  await expect(down.api.getRun("x")).rejects.toMatchObject({ status: 0, code: "network_error" });
});

test("getCheck, getPlaytest and getScene read the run's results", async () => {
  const check = { passed: false, rules: [] };
  const { api, fetchMock } = stubApi(() => json(check));
  expect(await api.getCheck("abc123")).toEqual(check);
  await api.getPlaytest("abc123");
  await api.getScene("abc123");
  expect(fetchMock.mock.calls.map(([url]) => url)).toEqual([
    "http://api.test/runs/abc123/check",
    "http://api.test/runs/abc123/playtest",
    "http://api.test/runs/abc123/scene",
  ]);
});

test("getLeftOut returns the list of left-out ink", async () => {
  const left_out = [{ kind: "specks", box: [1, 2, 0.5, 0.5] }];
  const { api, fetchMock } = stubApi(() => json({ left_out }));
  expect(await api.getLeftOut("abc123")).toEqual(left_out);
  expect(fetchMock.mock.calls[0][0]).toBe("http://api.test/runs/abc123/left-out");
});

test("checkLayout posts the layout as JSON to /check", async () => {
  const check = { passed: true, rules: [] };
  const { api, fetchMock } = stubApi(() => json(check));
  const layout = { version: 1, size_m: [80, 60], walls: [], covers: [], markers: {} } as unknown as Layout;
  expect(await api.checkLayout(layout)).toEqual(check);
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("http://api.test/check");
  expect(init?.method).toBe("POST");
  expect(JSON.parse(String(init?.body))).toEqual({ layout });
  expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
});

test("saveLayout posts the layout and the version the editor opened on", async () => {
  const { api, fetchMock } = stubApi(() => json(run, 202));
  const layout = { version: 1, size_m: [80, 60], walls: [], covers: [], markers: {} } as unknown as Layout;
  expect(await api.saveLayout("abc123", layout, 3)).toEqual(run);
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("http://api.test/runs/abc123/layout");
  expect(init?.method).toBe("POST");
  expect(JSON.parse(String(init?.body))).toEqual({ layout, base_version: 3 });
  expect(new Headers(init?.headers).get("Content-Type")).toBe("application/json");
});

test("a refused save is an ApiError with the server's code", async () => {
  const { api } = stubApi(() =>
    json({ error: { code: "conflict", message: "the run is running" } }, 409),
  );
  await expect(api.saveLayout("abc123", {} as Layout, 1)).rejects.toMatchObject({ status: 409, code: "conflict" });
});

test("sketchUrl is the full URL of the run's sheet picture", () => {
  const { api } = stubApi(() => json({}));
  expect(api.sketchUrl("abc 123")).toBe("http://api.test/runs/abc%20123/sketch.png");
});

test("a result that is not made yet is an ApiError not_ready", async () => {
  const { api } = stubApi(() =>
    json({ error: { code: "not_ready", message: "the scene of this run is not there yet" } }, 404),
  );
  await expect(api.getScene("abc123")).rejects.toMatchObject({ status: 404, code: "not_ready" });
});

test("sceneFileUrl is the full URL of the .glb or the preview", () => {
  const api = createApi({ baseUrl: "http://api.test/" });
  expect(api.sceneFileUrl("a b", "desert", "glb")).toBe("http://api.test/runs/a%20b/scene/desert.glb");
  expect(api.sceneFileUrl("a b", "desert", "preview")).toBe(
    "http://api.test/runs/a%20b/scene/desert.png",
  );
});

test("getRun returns the stages and getScene the layout version as the API sends them", async () => {
  const stage = {
    stage: "check",
    round: 0,
    layout_version: 1,
    started: "2026-11-26T10:00:00.000Z",
    seconds: 1.5,
    cost_usd: 0,
    outcome: "done",
  };
  const scene = { layout_version: 1, theme: "industrial", themes: [] };
  const { api } = stubApi(() => json({ ...run, stages: [stage] }));
  expect((await api.getRun("abc123")).stages[0].outcome).toBe("done");
  const { api: sceneApi } = stubApi(() => json(scene));
  expect((await sceneApi.getScene("abc123")).layout_version).toBe(1);
});

test("a fix-round question is told apart by its kind", () => {
  const ask = { interrupt_id: "i", round: 1, question: "q", options: [], skip: "skip" };
  expect(isFixRoundQuestion({ ...ask, kind: "fix_round" })).toBe(true);
  expect(isFixRoundQuestion({ ...ask, kind: "letters" })).toBe(false);
  expect(isFixRoundQuestion(ask)).toBe(false);
});
