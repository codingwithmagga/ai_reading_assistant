import type { BookImageFile, ChapterContent, ReadingProgress } from "../apiTypes";
import { isChapterContent, isReadingProgress } from "./apiValidation";
import { ApiError, requestJson, responseError } from "./apiRequest";

export function getChapterContent(bookId: string, chapterId: string): Promise<ChapterContent> {
  return requestJson(
    `/books/${encodeURIComponent(bookId)}/content/${encodeURIComponent(chapterId)}`,
    isChapterContent,
  );
}

/** The address of an image that a paragraph of the book refers to. */
export function bookImageUrl(bookId: string, imageId: string): string {
  return `/api/books/${encodeURIComponent(bookId)}/images/${encodeURIComponent(imageId)}`;
}

/** The file extension of each image type the backend stores. */
const IMAGE_EXTENSIONS: ReadonlyMap<string, string> = new Map([
  ["image/jpeg", "jpg"],
  ["image/png", "png"],
  ["image/gif", "gif"],
  ["image/webp", "webp"],
  ["image/svg+xml", "svg"],
]);

export async function getBookImage(bookId: string, imageId: string): Promise<BookImageFile> {
  const response = await fetch(bookImageUrl(bookId, imageId));
  if (!response.ok) {
    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      throw responseError(undefined, response.status);
    }
    throw responseError(payload, response.status);
  }
  const mediaType = response.headers.get("Content-Type")?.split(";")[0].trim() ?? "";
  const extension = IMAGE_EXTENSIONS.get(mediaType);
  if (extension === undefined) {
    throw new ApiError("The server returned an invalid response.");
  }
  return { extension, content: new Uint8Array(await response.arrayBuffer()) };
}

export function getReadingProgress(bookId: string): Promise<ReadingProgress> {
  return requestJson(
    `/books/${encodeURIComponent(bookId)}/progress`,
    isReadingProgress,
  );
}

export function saveReadingProgress(bookId: string, position: number): Promise<ReadingProgress> {
  return requestJson(
    `/books/${encodeURIComponent(bookId)}/progress`,
    isReadingProgress,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ position }),
    },
  );
}
