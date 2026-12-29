import type { ChapterContent, ReadingProgress } from "../apiTypes";
import { isChapterContent, isReadingProgress } from "./apiValidation";
import { requestJson } from "./apiRequest";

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
