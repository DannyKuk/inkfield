import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { StartPage } from "./start-page";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }), usePathname: () => "/" }));

const fetchMock = vi.fn();

beforeEach(() => {
  vi.stubGlobal("fetch", fetchMock);
});
afterEach(() => {
  vi.unstubAllGlobals();
  fetchMock.mockReset();
  push.mockReset();
});

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

function chooseFile(file: File) {
  fireEvent.change(screen.getByTestId("file-input"), { target: { files: [file] } });
}

test("says what Inkfield does, and shows a photo, both samples and Draw a map together", () => {
  render(<StartPage />);
  expect(screen.getByRole("heading", { name: "Your sketch, built and played." })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Upload a photo" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Choose photo" })).toBeInTheDocument();
  expect(screen.getByText("Or drop a photo anywhere on this page")).toBeInTheDocument();
  expect(screen.getByText("PNG, JPG, HEIC")).toBeInTheDocument();
  expect(screen.getByText("up to 15 MB")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Use the whiteboard sketch sample" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Use the tablet sketch sample" })).toBeInTheDocument();
});

test("Draw a map sits in the header, the hero and the row of ways in, and opens the editor page", () => {
  render(<StartPage />);
  const buttons = screen.getAllByRole("button", { name: "Draw a map" });
  expect(buttons).toHaveLength(3);
  for (const button of buttons) {
    push.mockReset();
    fireEvent.click(button);
    expect(push).toHaveBeenCalledWith("/draw");
  }
  expect(fetchMock).not.toHaveBeenCalled();
});

test("Upload a photo and Choose photo both open the file chooser", () => {
  const click = vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => {});
  render(<StartPage />);
  fireEvent.click(screen.getByRole("button", { name: "Upload a photo" }));
  fireEvent.click(screen.getByRole("button", { name: "Choose photo" }));
  expect(click).toHaveBeenCalledTimes(2);
  click.mockRestore();
});

test("dragging a file over the page shows the drop frame, and leaving hides it", () => {
  const { container } = render(<StartPage />);
  const page = container.firstElementChild!;
  fireEvent.dragOver(page, { dataTransfer: { types: ["Files"], files: [] } });
  expect(screen.getByText("Drop to read this sketch")).toBeInTheDocument();
  fireEvent.dragLeave(page, { relatedTarget: null });
  expect(screen.queryByText("Drop to read this sketch")).not.toBeInTheDocument();
});

test("a chosen photo is posted as an image and opens the run", async () => {
  fetchMock.mockResolvedValue(json({ id: "run 7" }, 202));
  render(<StartPage />);
  chooseFile(new File(["x"], "sketch.png", { type: "image/png" }));
  expect(await screen.findByText("Uploading sketch.png…")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Choose photo" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Upload a photo" })).toBeDisabled();
  await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/run%207"));
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toMatch(/\/runs$/);
  expect(init.method).toBe("POST");
  expect((init.body as FormData).get("image")).toBeInstanceOf(Blob);
});

test("a HEIC photo with no type is accepted by its name", async () => {
  fetchMock.mockResolvedValue(json({ id: "r1" }, 202));
  render(<StartPage />);
  chooseFile(new File(["x"], "IMG_0001.HEIC", { type: "" }));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/r1"));
});

test("a file of the wrong type or size is refused without calling the server", () => {
  render(<StartPage />);
  chooseFile(new File(["x"], "notes.pdf", { type: "application/pdf" }));
  expect(screen.getByRole("alert")).toHaveTextContent(
    "Use a PNG, JPG or HEIC photo of your sketch. notes.pdf is a PDF file.",
  );
  const big = new File(["x"], "big.png", { type: "image/png" });
  Object.defineProperty(big, "size", { value: 16 * 1024 * 1024 });
  chooseFile(big);
  expect(screen.getByRole("alert")).toHaveTextContent("The photo is larger than 15 MB.");
  expect(screen.getByRole("alert")).toHaveTextContent("big.png is 16 MB.");
  expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
  expect(fetchMock).not.toHaveBeenCalled();
});

test("a sample is fetched from the app and posted as an image", async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(new Blob(["png bytes"], { type: "image/png" })))
    .mockResolvedValueOnce(json({ id: "r2" }, 202));
  render(<StartPage />);
  fireEvent.click(screen.getByRole("button", { name: "Use the whiteboard sketch sample" }));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/r2"));
  expect(fetchMock.mock.calls[0][0]).toBe("/samples/whiteboard-sketch.png");
  const image = (fetchMock.mock.calls[1][1].body as FormData).get("image") as File;
  expect(image.name).toBe("whiteboard-sketch.png");
});

test("a started sample shows its file name while it uploads and the other ways in are off", async () => {
  fetchMock
    .mockResolvedValueOnce(new Response(new Blob(["png bytes"], { type: "image/png" })))
    .mockImplementationOnce(() => new Promise(() => {}));
  render(<StartPage />);
  fireEvent.click(screen.getByRole("button", { name: "Use the tablet sketch sample" }));
  expect(await screen.findByText("Uploading tablet-sketch.png…")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Use the whiteboard sketch sample" })).toBeDisabled();
});

test("a failed upload shows an error and Try again starts it once more", async () => {
  fetchMock.mockRejectedValueOnce(new TypeError("offline")).mockResolvedValueOnce(json({ id: "r3" }, 202));
  render(<StartPage />);
  chooseFile(new File(["x"], "sketch.jpg", { type: "image/jpeg" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "The upload didn't go through.",
  );
  expect(screen.getByRole("button", { name: "Choose photo" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "Try again" }));
  await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/r3"));
});

test("a server refusal is explained in plain words", async () => {
  fetchMock.mockResolvedValue(json({ error: { code: "unsupported_type", message: "nope" } }, 415));
  render(<StartPage />);
  chooseFile(new File(["x"], "sketch.png", { type: "image/png" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("This file type isn't supported.");
  expect(alert).toHaveTextContent("sketch.png isn't a photo the server can read.");
  expect(screen.queryByRole("button", { name: "Try again" })).not.toBeInTheDocument();
});

test("a photo with too many pixels is not called a big file", async () => {
  fetchMock.mockResolvedValue(json({ error: { code: "image_too_big", message: "pixels" } }, 413));
  render(<StartPage />);
  chooseFile(new File(["x"], "wide.png", { type: "image/png" }));
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("The photo has too many pixels.");
  expect(alert).toHaveTextContent("wide.png is too large to read.");
  expect(alert).not.toHaveTextContent("15 MB");
});

test("a server error that is not about the file can be tried again", async () => {
  fetchMock.mockResolvedValue(json({ error: { code: "http_error", message: "busy" } }, 503));
  render(<StartPage />);
  chooseFile(new File(["x"], "sketch.png", { type: "image/png" }));
  await screen.findByRole("alert");
  expect(screen.getByRole("button", { name: "Try again" })).toBeInTheDocument();
});

test("a file dropped on the drop zone starts a run, and a wrong one is refused", async () => {
  fetchMock.mockResolvedValue(json({ id: "r9" }, 202));
  render(<StartPage />);
  const zone = screen.getByText("Or drop a photo anywhere on this page");
  fireEvent.drop(zone, { dataTransfer: { files: [new File(["x"], "notes.txt", { type: "text/plain" })] } });
  expect(screen.getByRole("alert")).toHaveTextContent("This file type isn't supported");
  expect(fetchMock).not.toHaveBeenCalled();
  fireEvent.drop(zone, { dataTransfer: { files: [new File(["x"], "sketch.png", { type: "image/png" })] } });
  await waitFor(() => expect(push).toHaveBeenCalledWith("/runs/r9"));
});
