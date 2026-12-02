import type { Book, Series } from "../apiTypes";
import { isArrayOf, isBook, isSeries } from "./apiValidation";
import { requestJson } from "./apiRequest";

const JSON_HEADERS = { "Content-Type": "application/json" };

export function getSeries(): Promise<Series[]> {
  return requestJson("/series", (value): value is Series[] => isArrayOf(value, isSeries));
}

export function createSeries(name: string): Promise<Series> {
  return requestJson("/series", isSeries, {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({ name }),
  });
}

export function setBookSeries(bookId: string, seriesId: string, volume: number): Promise<Book> {
  if (!Number.isSafeInteger(volume) || volume < 1) {
    throw new RangeError("Volume must be a positive safe integer.");
  }
  return requestJson(`/books/${encodeURIComponent(bookId)}/series`, isBook, {
    method: "PUT",
    headers: JSON_HEADERS,
    body: JSON.stringify({ series_id: seriesId, volume }),
  });
}

export function removeBookFromSeries(bookId: string): Promise<Book> {
  return requestJson(`/books/${encodeURIComponent(bookId)}/series`, isBook, {
    method: "DELETE",
  });
}
