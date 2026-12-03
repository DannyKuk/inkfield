import { ApiError } from "@/lib/api";

export const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;

export const SAMPLES = [
  { id: "whiteboard-sketch", name: "Whiteboard sketch", src: "/samples/whiteboard-sketch.png" },
  { id: "tablet-sketch", name: "Tablet sketch", src: "/samples/tablet-sketch.png" },
] as const;

export type StartError = { title: string; detail: string };

const UPLOAD_ERROR: StartError = {
  title: "The upload didn't go through.",
  detail: "The server couldn't be reached. Check the connection and try again; nothing was saved.",
};

function typeError(name: string): StartError {
  const ext = /\.([a-z0-9]+)$/i.exec(name)?.[1]?.toUpperCase();
  return {
    title: "This file type isn't supported.",
    detail: `Use a PNG, JPG or HEIC photo of your sketch. ${name} ${ext && !IMAGE_EXTENSION.test(name) ? `is a ${ext} file` : "isn't a photo the server can read"}.`,
  };
}

function sizeError(name: string, bytes?: number): StartError {
  const mb = bytes === undefined ? "" : ` is ${Math.ceil(bytes / (1024 * 1024))} MB`;
  return {
    title: "The photo is larger than 15 MB.",
    detail: `${name}${mb || " is too big"}. Take the photo at a lower resolution, or crop it to the paper.`,
  };
}

function pixelsError(name: string): StartError {
  return {
    title: "The photo has too many pixels.",
    detail: `${name} is too large to read. Take the photo at a lower resolution, or crop it to the paper.`,
  };
}

const IMAGE_TYPES = ["image/png", "image/jpeg", "image/heic", "image/heif"];
const IMAGE_EXTENSION = /\.(png|jpe?g|heic|heif)$/i;

/** The error for a file the server would refuse, or null; HEIC often has no type, so the name counts too. */
export function checkImageFile(file: File): StartError | null {
  if (!IMAGE_TYPES.includes(file.type.toLowerCase()) && !IMAGE_EXTENSION.test(file.name)) {
    return typeError(file.name);
  }
  return file.size > MAX_UPLOAD_BYTES ? sizeError(file.name, file.size) : null;
}

/** Plain words for a failed start; `file` is the photo that was sent. */
export function startErrorMessage(error: unknown, file?: { name: string; size?: number }): StartError {
  const name = file?.name ?? "The file";
  if (error instanceof ApiError) {
    if (error.code === "unsupported_type") return typeError(name);
    if (error.code === "image_too_big") return pixelsError(name);
    if (error.code === "too_large") return sizeError(name, file?.size);
    if (error.code === "corrupt_image") {
      return { title: "This image couldn't be read.", detail: `${name} may be damaged. Try another photo of your sketch.` };
    }
  }
  return UPLOAD_ERROR;
}

const REFUSED = ["unsupported_type", "image_too_big", "too_large", "corrupt_image"];

/** A refused file stays refused; only a connection or server trouble is worth trying again. */
export function canRetry(error: unknown): boolean {
  return !(error instanceof ApiError && REFUSED.includes(error.code));
}
