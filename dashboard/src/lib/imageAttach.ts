export const MAX_IMAGE_ATTACHMENTS = 3;
export const MAX_IMAGE_DIMENSION = 1600;
export const MAX_IMAGE_FILE_BYTES = 10 * 1024 * 1024;
export const ACCEPTED_IMAGE_TYPES = ['image/jpeg', 'image/png'] as const;
export type AcceptedImageType = (typeof ACCEPTED_IMAGE_TYPES)[number];

export interface PendingImageAttachment {
  id: string;
  name: string;
  mimeType: string;
  status: 'uploading' | 'ready';
  imageId?: string;
}

export interface PreparedImage {
  bytes: Uint8Array;
  mimeType: AcceptedImageType;
  width: number;
  height: number;
}

export interface ImagePrepareDeps {
  decode?: (
    file: File,
  ) => Promise<{
    width: number;
    height: number;
    close?: () => void;
    source: CanvasImageSource;
  }>;
  createCanvas?: () => HTMLCanvasElement;
}

export function scaledDimensions(
  width: number,
  height: number,
  maxDimension = MAX_IMAGE_DIMENSION,
): { width: number; height: number } {
  if (!Number.isFinite(width) || !Number.isFinite(height) || width <= 0 || height <= 0) {
    return { width: 0, height: 0 };
  }
  const longest = Math.max(width, height);
  if (longest <= maxDimension) {
    return { width: Math.round(width), height: Math.round(height) };
  }
  const scale = maxDimension / longest;
  return {
    width: Math.max(1, Math.round(width * scale)),
    height: Math.max(1, Math.round(height * scale)),
  };
}

export function validateImageFile(file: File): AcceptedImageType {
  if (!(ACCEPTED_IMAGE_TYPES as readonly string[]).includes(file.type)) {
    throw new Error('Only JPEG and PNG images are supported.');
  }
  if (file.size <= 0) {
    throw new Error('Image file is empty.');
  }
  if (file.size > MAX_IMAGE_FILE_BYTES) {
    throw new Error('Image file is too large (10 MB maximum).');
  }
  return file.type as AcceptedImageType;
}

async function defaultDecode(file: File) {
  if (typeof createImageBitmap === 'function') {
    const bitmap = await createImageBitmap(file);
    return {
      width: bitmap.width,
      height: bitmap.height,
      close: () => bitmap.close(),
      source: bitmap as unknown as CanvasImageSource,
    };
  }
  const objectUrl = URL.createObjectURL(file);
  try {
    const image = await new Promise<HTMLImageElement>((resolve, reject) => {
      const element = new Image();
      element.onload = () => resolve(element);
      element.onerror = () => reject(new Error('Could not read this image.'));
      element.src = objectUrl;
    });
    return {
      width: image.naturalWidth,
      height: image.naturalHeight,
      source: image as unknown as CanvasImageSource,
    };
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

function canvasToBytes(canvas: HTMLCanvasElement, mimeType: AcceptedImageType): Promise<Uint8Array> {
  return new Promise((resolve, reject) => {
    if (typeof canvas.toBlob !== 'function') {
      reject(new Error('Image processing is unavailable in this browser.'));
      return;
    }
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          reject(new Error('Could not prepare this image.'));
          return;
        }
        void blob
          .arrayBuffer()
          .then((buffer) => resolve(new Uint8Array(buffer)))
          .catch(() => reject(new Error('Could not prepare this image.')));
      },
      mimeType,
      mimeType === 'image/jpeg' ? 0.85 : undefined,
    );
  });
}

/**
 * Decode, downscale to <=1600px and re-encode through canvas. Re-encoding
 * strips EXIF/metadata while keeping only JPEG/PNG output.
 */
export async function prepareImageFile(
  file: File,
  deps: ImagePrepareDeps = {},
): Promise<PreparedImage> {
  const mimeType = validateImageFile(file);
  const decode = deps.decode ?? defaultDecode;
  const decoded = await decode(file);
  const target = scaledDimensions(decoded.width, decoded.height);
  if (target.width <= 0 || target.height <= 0) {
    decoded.close?.();
    throw new Error('Could not read this image.');
  }
  let canvas: HTMLCanvasElement;
  try {
    canvas = deps.createCanvas
      ? deps.createCanvas()
      : document.createElement('canvas');
    canvas.width = target.width;
    canvas.height = target.height;
    const context = canvas.getContext('2d');
    if (!context) {
      throw new Error('Image processing is unavailable in this browser.');
    }
    context.drawImage(decoded.source, 0, 0, target.width, target.height);
    const bytes = await canvasToBytes(canvas, mimeType);
    if (bytes.length === 0) {
      throw new Error('Could not prepare this image.');
    }
    return { bytes, mimeType, width: target.width, height: target.height };
  } finally {
    decoded.close?.();
  }
}
