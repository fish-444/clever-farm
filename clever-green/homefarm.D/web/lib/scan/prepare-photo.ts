// Prepares a phone photo for upload: upright, at most MAX_SIDE pixels on the long side, re-encoded as JPEG.
// Re-encoding through a canvas also drops the EXIF block, so the location stored in the photo is not uploaded.

/** Longest side of the uploaded photo in pixels. Proposal: check against the detector's input size before release. */
export const MAX_SIDE = 2048;
const JPEG_QUALITY = 0.85;

export interface PreparedPhoto {
  blob: Blob;
  width: number;
  height: number;
}

export function fitInside(width: number, height: number, maxSide: number): { width: number; height: number } {
  const scale = Math.min(1, maxSide / Math.max(width, height));
  return { width: Math.max(1, Math.round(width * scale)), height: Math.max(1, Math.round(height * scale)) };
}

export async function preparePhoto(photo: Blob, maxSide: number = MAX_SIDE): Promise<PreparedPhoto> {
  // "from-image" applies the EXIF orientation, so the pixels are upright.
  const bitmap = await createImageBitmap(photo, { imageOrientation: "from-image" });
  try {
    const { width, height } = fitInside(bitmap.width, bitmap.height, maxSide);
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext("2d");
    if (!ctx) throw new Error("canvas not available");
    ctx.drawImage(bitmap, 0, 0, width, height);
    const blob = await new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/jpeg", JPEG_QUALITY));
    if (!blob) throw new Error("photo could not be encoded");
    return { blob, width, height };
  } finally {
    bitmap.close();
  }
}
