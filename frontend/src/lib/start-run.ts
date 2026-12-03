import { ApiError } from "@/lib/api";

export const MAX_UPLOAD_BYTES = 15 * 1024 * 1024;

export const SAMPLES = [
  { id: "whiteboard-sketch", name: "Whiteboard sketch", src: "/samples/whiteboard-sketch.png" },
  { id: "tablet-sketch", name: "Digital sketch", src: "/samples/tablet-sketch.png" },
] as const;

const TYPE_ERROR = "This file type isn't supported (PNG, JPG or HEIC).";
const SIZE_ERROR = "The file is larger than 15 MB.";
const UPLOAD_ERROR = "Upload failed. Check the connection and try again.";

const IMAGE_TYPES = ["image/png", "image/jpeg", "image/heic", "image/heif"];
const IMAGE_EXTENSION = /\.(png|jpe?g|heic|heif)$/i;

/** The message for a file the server would refuse, or null; HEIC often has no type, so the name counts too. */
export function checkImageFile(file: File): string | null {
  if (!IMAGE_TYPES.includes(file.type.toLowerCase()) && !IMAGE_EXTENSION.test(file.name)) {
    return TYPE_ERROR;
  }
  return file.size > MAX_UPLOAD_BYTES ? SIZE_ERROR : null;
}

/** Plain words for a failed start. */
export function startErrorMessage(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.code === "unsupported_type") return TYPE_ERROR;
    if (error.code === "image_too_big" || error.code === "too_large") return SIZE_ERROR;
    if (error.code === "corrupt_image") return "This image couldn't be read. Try another photo.";
  }
  return UPLOAD_ERROR;
}

const REFUSED = ["unsupported_type", "image_too_big", "too_large", "corrupt_image"];

/** A refused file stays refused; only a connection or server trouble is worth trying again. */
export function canRetry(error: unknown): boolean {
  return !(error instanceof ApiError && REFUSED.includes(error.code));
}
