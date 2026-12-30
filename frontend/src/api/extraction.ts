import type {
  BookKindChoice,
  Chapter,
  ExtractionCoverageChapter,
  ExtractionJob,
} from "../apiTypes";
import {
  isArrayOf,
  isChapter,
  isExtractionCoverageChapter,
  isExtractionJob,
} from "./apiValidation";
import { requestJson, responseError } from "./apiRequest";

export function getBookJobs(bookId: string): Promise<ExtractionJob[]> {
  return requestJson(
    `/books/${encodeURIComponent(bookId)}/jobs`,
    (value): value is ExtractionJob[] => isArrayOf(value, isExtractionJob),
  );
}

export function getExtractionCoverage(bookId: string): Promise<ExtractionCoverageChapter[]> {
  return requestJson(
    `/books/${encodeURIComponent(bookId)}/extraction-coverage`,
    (value): value is ExtractionCoverageChapter[] =>
      isArrayOf(value, isExtractionCoverageChapter),
  );
}

function assertChapterRange(minChapterIndex: number, maxChapterIndex: number | null) {
  if (
    !Number.isSafeInteger(minChapterIndex) || minChapterIndex < 0 ||
    (maxChapterIndex !== null &&
      (!Number.isSafeInteger(maxChapterIndex) || maxChapterIndex < minChapterIndex))
  ) {
    throw new RangeError("Chapter index must be a non-negative safe integer.");
  }
}

export function startExtractionJob(
  bookId: string,
  maxChapterIndex: number | null,
  minChapterIndex = 0,
): Promise<ExtractionJob> {
  assertChapterRange(minChapterIndex, maxChapterIndex);
  return requestJson(
    `/books/${encodeURIComponent(bookId)}/extraction-jobs`,
    isExtractionJob,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ min_chapter_index: minChapterIndex, max_chapter_index: maxChapterIndex }),
    },
  );
}

export function getChapters(bookId: string): Promise<Chapter[]> {
  return requestJson(
    `/books/${encodeURIComponent(bookId)}/chapters`,
    (value): value is Chapter[] => isArrayOf(value, isChapter),
  );
}

/**
 * Discards the notes of a chapter range (default: the whole book) and extracts it again.
 * A new book kind is only valid together with the whole book.
 */
export function reExtractBook(
  bookId: string,
  minChapterIndex = 0,
  maxChapterIndex: number | null = null,
  kindChoice?: BookKindChoice,
): Promise<ExtractionJob> {
  assertChapterRange(minChapterIndex, maxChapterIndex);
  if (kindChoice && (minChapterIndex !== 0 || maxChapterIndex !== null)) {
    throw new RangeError("A new book kind needs the whole book to be extracted again.");
  }
  return requestJson(
    `/books/${encodeURIComponent(bookId)}/re-extraction`,
    isExtractionJob,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        min_chapter_index: minChapterIndex,
        max_chapter_index: maxChapterIndex,
        ...(kindChoice && {
          kind: kindChoice.kind,
          ...(kindChoice.subject !== null && { subject: kindChoice.subject }),
        }),
      }),
    },
  );
}

function jobActionPath(bookId: string, jobId: string, action: string): string {
  return `/books/${encodeURIComponent(bookId)}/extraction-jobs/${encodeURIComponent(jobId)}/${action}`;
}

/** A queued job is paused at once, a running one after its current block. */
export function pauseExtractionJob(bookId: string, jobId: string): Promise<ExtractionJob> {
  return requestJson(jobActionPath(bookId, jobId, "pause"), isExtractionJob, { method: "POST" });
}

export function resumeExtractionJob(bookId: string, jobId: string): Promise<ExtractionJob> {
  return requestJson(jobActionPath(bookId, jobId, "resume"), isExtractionJob, { method: "POST" });
}

/** Queues a completed job again to re-extract only the blocks it skipped. */
export function retrySkippedExtractionBlocks(
  bookId: string,
  jobId: string,
): Promise<ExtractionJob> {
  return requestJson(jobActionPath(bookId, jobId, "retry-skipped"), isExtractionJob, {
    method: "POST",
  });
}

/** Queues a completed job again to write all summaries of the book anew; notes are kept. */
export function rewriteSummaries(bookId: string, jobId: string): Promise<ExtractionJob> {
  return requestJson(jobActionPath(bookId, jobId, "rewrite-summaries"), isExtractionJob, {
    method: "POST",
  });
}

/** Cancels a job; a running one ends after its current block. */
export async function cancelExtractionJob(
  bookId: string,
  jobId: string,
  keepNotes: boolean,
): Promise<void> {
  const response = await fetch(`/api${jobActionPath(bookId, jobId, "cancel")}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ keep_notes: keepNotes }),
  });
  if (!response.ok) {
    let payload: unknown;
    try { payload = await response.json(); } catch { throw responseError(undefined, response.status); }
    throw responseError(payload, response.status);
  }
}
