import type { AutomaticBackup, BackupDownload, Book, BookKindChoice, UploadedBook } from "../apiTypes";
import {
  isArrayOf,
  isAutomaticBackup,
  isBook,
  isUploadedBook,
  isRecord,
  isSkippedBackupBooks,
} from "./apiValidation";
import { ApiError, requestJson, responseError } from "./apiRequest";

export function getBooks(): Promise<Book[]> {
  return requestJson("/books", (value): value is Book[] => isArrayOf(value, isBook));
}

export async function deleteBook(bookId: string): Promise<void> {
  const response = await fetch(`/api/books/${encodeURIComponent(bookId)}`, { method: "DELETE" });
  if (!response.ok) {
    let payload: unknown;
    try { payload = await response.json(); } catch { throw responseError(undefined, response.status); }
    throw responseError(payload, response.status);
  }
}

const NOVEL: BookKindChoice = { kind: "fiction", subject: null };

export function uploadBook(
  file: File,
  retryFailed = false,
  kindChoice: BookKindChoice = NOVEL,
): Promise<UploadedBook> {
  const body = new FormData();
  body.append("file", file);
  body.append("retry_failed", String(retryFailed));
  body.append("kind", kindChoice.kind);
  if (kindChoice.subject !== null) {
    body.append("subject", kindChoice.subject);
  }
  return requestJson("/books", isUploadedBook, { method: "POST", body });
}

export function updateBookKind(bookId: string, kindChoice: BookKindChoice): Promise<Book> {
  return requestJson(`/books/${encodeURIComponent(bookId)}`, isBook, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(kindChoice),
  });
}

export function updateWholeBookLookup(bookId: string, enabled: boolean): Promise<Book> {
  return requestJson(`/books/${encodeURIComponent(bookId)}/whole-book-lookup`, isBook, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled }),
  });
}

const SKIPPED_BOOKS_HEADER = "X-Backup-Skipped-Books";

function parseSkippedBooks(header: string | null): BackupDownload["skippedBooks"] {
  if (header === null) {
    return null;
  }
  let value: unknown;
  try {
    value = JSON.parse(header);
  } catch {
    throw new ApiError("The server returned an invalid response.");
  }
  if (!isSkippedBackupBooks(value)) {
    throw new ApiError("The server returned an invalid response.");
  }
  return value;
}

export async function getBackup(): Promise<BackupDownload> {
  const response = await fetch("/api/backup");
  if (!response.ok) {
    let payload: unknown;
    try { payload = await response.json(); } catch { throw responseError(undefined, response.status); }
    throw responseError(payload, response.status);
  }
  return {
    blob: await response.blob(),
    skippedBooks: parseSkippedBooks(response.headers.get(SKIPPED_BOOKS_HEADER)),
  };
}

export function getAutomaticBackup(): Promise<AutomaticBackup> {
  return requestJson("/backup/automatic", isAutomaticBackup);
}

export function restoreBackup(file: File): Promise<{ restored: number }> {
  const body = new FormData();
  body.append("file", file);
  return requestJson(
    "/backup",
    (value): value is { restored: number } =>
      isRecord(value) && typeof value.restored === "number" &&
      Number.isSafeInteger(value.restored) && value.restored >= 0,
    { method: "POST", body },
  );
}
