import { FormEvent, useEffect, useRef, useState } from "react";
import {
  Book,
  BookKindChoice,
  Chapter,
  ExtractionJob,
  getBookJobs,
  getChapters,
  cancelExtractionJob,
  pauseExtractionJob,
  reExtractBook,
  resumeExtractionJob,
  retrySkippedExtractionBlocks,
  rewriteSummaries as requestSummaryRewrite,
  startExtractionJob,
} from "./api";
import { Copy, getErrorMessage } from "./i18n";

/** Error code of a job that was cancelled with its notes kept. */
const CANCELLED_ERROR_CODE = "ExtractionCancelled";

const EXTRACTABLE_STATUSES = ["parsed", "extracting", "error", "ready"];

/**
 * Owns a book's extraction job, the chosen chapter range, and job polling.
 *
 * `onJobPhaseChanged` runs whenever the job starts, pauses, ends, or disappears after
 * the initial load, so the caller can reload the backend book status.
 */
export function useExtraction(book: Book, copy: Copy, onJobPhaseChanged: () => void) {
  const supported = EXTRACTABLE_STATUSES.includes(book.status);
  const [chapters, setChapters] = useState<Chapter[] | null>(null);
  const [job, setJob] = useState<ExtractionJob | null>(null);
  const [chapterLimit, setChapterLimit] = useState("all");
  const [chapterStart, setChapterStart] = useState("0");
  const [loading, setLoading] = useState(supported);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const startingRef = useRef(false);
  const interrupted =
    job?.status === "running" &&
    job.lease_expires_at !== null &&
    Date.parse(job.lease_expires_at) <= Date.now();
  const paused = job?.status === "pending" && job.paused;
  const waitingUntil = job?.status === "pending" && !job.paused ? job.resume_at : null;
  const cancelled =
    job?.status === "error" && job.error_code === CANCELLED_ERROR_CODE;
  const stopRequest = job?.status === "running" ? job.stop_request : null;
  const pauseRequested = stopRequest === "pause";
  const cancelRequested = stopRequest !== null && !pauseRequested;
  // Polling continues while a stop request waits for the end of the current block.
  const isActive =
    (job?.status === "pending" && !job.paused) ||
    (job?.status === "running" && !interrupted);
  const jobPhase =
    job === null ? "none" : isActive ? "active" : paused ? "paused" : job.status;
  const previousJobPhase = useRef<string | null>(null);
  const [cancelDialogOpen, setCancelDialogOpen] = useState(false);
  const [rewriteDialogOpen, setRewriteDialogOpen] = useState(false);
  const [reExtractDialogOpen, setReExtractDialogOpen] = useState(false);
  const [reExtractStart, setReExtractStart] = useState("0");
  const [reExtractLimit, setReExtractLimit] = useState("all");

  useEffect(() => {
    if (!supported) {
      return;
    }
    let active = true;
    setLoading(true);
    Promise.all([getChapters(book.id), getBookJobs(book.id)])
      .then(([bookChapters, jobs]) => {
        if (!active) {
          return;
        }
        const extractionJob = jobs.find((item) => item.type === "extraction") ?? null;
        setChapters(bookChapters);
        setJob(extractionJob);
        setChapterStart(String(extractionJob?.min_chapter_index ?? 0));
        setChapterLimit(
          extractionJob !== null &&
            extractionJob.status !== "completed" &&
            extractionJob.max_chapter_index !== null
            ? String(extractionJob.max_chapter_index)
            : "all",
        );
        setError(null);
      })
      .catch(() => {
        if (active) {
          setError(copy.extractionStatusFailed);
        }
      })
      .finally(() => {
        if (active) {
          setLoading(false);
        }
      });

    return () => {
      active = false;
    };
  }, [book.id, copy, supported]);

  useEffect(() => {
    if (loading) {
      return;
    }
    const previous = previousJobPhase.current;
    previousJobPhase.current = jobPhase;
    if (previous !== null && previous !== jobPhase) {
      onJobPhaseChanged();
    }
  }, [loading, jobPhase, onJobPhaseChanged]);

  useEffect(() => {
    if (!isActive) {
      return;
    }

    let active = true;
    const poll = async () => {
      try {
        const jobs = await getBookJobs(book.id);
        if (active) {
          const extractionJob =
            jobs.find((item) => item.type === "extraction") ?? null;
          setJob(extractionJob);
          if (extractionJob?.status === "completed") {
            setChapterLimit("all");
          }
          setError(null);
        }
      } catch {
        if (active) {
          setError(copy.extractionStatusFailed);
        }
      }
    };
    const interval = window.setInterval(() => void poll(), 1000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [book.id, copy, isActive]);

  async function submitExtraction(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (startingRef.current || !chapters?.length) {
      return;
    }

    startingRef.current = true;
    setStarting(true);
    setError(null);
    const maxChapterIndex =
      chapterLimit === "all" ? null : Number(chapterLimit);
    try {
      setJob(await startExtractionJob(book.id, maxChapterIndex, Number(chapterStart)));
      setDialogOpen(false);
    } catch (requestError) {
      setError(
        `${copy.extractionRequestFailed} ${getErrorMessage(requestError, copy)}`,
      );
    } finally {
      startingRef.current = false;
      setStarting(false);
    }
  }

  function openReExtractDialog() {
    setReExtractStart("0");
    setReExtractLimit("all");
    setReExtractDialogOpen(true);
  }

  function changeReExtractStart(start: string) {
    setReExtractStart(start);
    if (reExtractLimit !== "all" && Number(reExtractLimit) < Number(start)) {
      setReExtractLimit("all");
    }
  }

  async function reExtract() {
    if (startingRef.current) {
      return;
    }

    startingRef.current = true;
    setStarting(true);
    setError(null);
    try {
      const newJob = await reExtractBook(
        book.id,
        Number(reExtractStart),
        reExtractLimit === "all" ? null : Number(reExtractLimit),
      );
      setJob(newJob);
      setChapterStart(String(newJob.min_chapter_index));
      setChapterLimit(
        newJob.max_chapter_index === null ? "all" : String(newJob.max_chapter_index),
      );
    } catch (requestError) {
      setError(
        `${copy.reExtractFailed} ${getErrorMessage(requestError, copy)}`,
      );
    } finally {
      setReExtractDialogOpen(false);
      startingRef.current = false;
      setStarting(false);
    }
  }

  /** Gives the book a new kind and extracts the whole book again; errors go to the caller. */
  async function reExtractWithKind(kindChoice: BookKindChoice) {
    const newJob = await reExtractBook(book.id, 0, null, kindChoice);
    setJob(newJob);
    setChapterStart("0");
    setChapterLimit("all");
  }

  async function runJobAction(action: () => Promise<void>) {
    if (startingRef.current) {
      return;
    }
    startingRef.current = true;
    setStarting(true);
    setError(null);
    try {
      await action();
    } catch (requestError) {
      setError(`${copy.extractionControlFailed} ${getErrorMessage(requestError, copy)}`);
    } finally {
      startingRef.current = false;
      setStarting(false);
    }
  }

  const pause = () =>
    job && runJobAction(async () => setJob(await pauseExtractionJob(book.id, job.id)));
  const resume = () =>
    job && runJobAction(async () => setJob(await resumeExtractionJob(book.id, job.id)));

  const retrySkipped = () =>
    job &&
    runJobAction(async () => setJob(await retrySkippedExtractionBlocks(book.id, job.id)));

  async function rewriteSummaries() {
    setRewriteDialogOpen(false);
    if (!job) {
      return;
    }
    await runJobAction(async () => setJob(await requestSummaryRewrite(book.id, job.id)));
  }

  async function cancel(keepNotes: boolean) {
    setCancelDialogOpen(false);
    if (!job) {
      return;
    }
    await runJobAction(async () => {
      await cancelExtractionJob(book.id, job.id, keepNotes);
      const jobs = await getBookJobs(book.id);
      setJob(jobs.find((item) => item.type === "extraction") ?? null);
    });
  }

  function changeChapterStart(start: string) {
    setChapterStart(start);
    if (chapterLimit !== "all" && Number(chapterLimit) < Number(start)) {
      setChapterLimit("all");
    }
  }

  const chapterTitle = (index: number) => {
    const chapter = chapters?.find((item) => item.index === index);
    return chapter?.title ?? `${copy.chapter} ${index + 1}`;
  };
  // A failed job continues at its first unfinished block, so the start chapter is fixed.
  const resumeFrom =
    job?.status === "error" && job.last_completed_chapter_index !== null
      ? chapterTitle(job.last_completed_chapter_index)
      : null;

  const canStart =
    !loading &&
    !isActive &&
    !paused &&
    Boolean(chapters?.length) &&
    // The card's book status can lag behind a job that was stopped and removed.
    (book.status === "parsed" ||
      (book.status === "extracting" && job === null) ||
      interrupted ||
      job?.status === "error" ||
      job?.status === "completed");
  const canReExtract =
    canStart && !starting && (job?.status === "completed" || job?.status === "error" || interrupted);
  const submitLabel = starting
    ? copy.extractionCheck
    : interrupted
      ? copy.resumeInterruptedExtraction
      : cancelled
        ? copy.continueExtraction
        : job?.status === "error"
      ? copy.retryExtraction
      : job?.status === "completed"
        ? copy.continueExtraction
        : copy.startExtraction;

  return {
    supported,
    chapters,
    job,
    interrupted,
    loading,
    starting,
    error,
    dismissError: () => setError(null),
    canStart,
    submitLabel,
    chapterStart,
    chapterLimit,
    resumeFrom,
    changeChapterStart,
    setChapterLimit,
    submitExtraction,
    reExtract,
    reExtractWithKind,
    // The backend refuses a kind change while a job is pending, running, or paused.
    jobBlocksKindChange: job?.status === "pending" || job?.status === "running",
    canReExtract,
    reExtractDialogOpen,
    reExtractStart,
    reExtractLimit,
    changeReExtractStart,
    setReExtractLimit,
    openReExtractDialog,
    closeReExtractDialog: () => setReExtractDialogOpen(false),
    paused,
    waitingUntil,
    cancelled,
    stopRequest,
    canPause: !loading && !starting && isActive && stopRequest === null && !interrupted,
    canResume: !loading && !starting && (paused || waitingUntil !== null || pauseRequested),
    canCancel: !loading && !starting && (isActive || paused) && !cancelRequested,
    pause,
    resume,
    skippedBlocks: job?.skipped_blocks ?? 0,
    blocksWithoutFacts: job?.blocks_without_facts ?? 0,
    skippedSummaries: job?.skipped_summaries ?? 0,
    canRetrySkipped:
      !loading && !starting && job?.status === "completed" &&
      job.skipped_blocks + job.blocks_without_facts + job.skipped_summaries > 0,
    retrySkipped,
    canRewriteSummaries: !loading && !starting && job?.status === "completed",
    rewriteSummaries,
    rewriteDialogOpen,
    openRewriteDialog: () => setRewriteDialogOpen(true),
    closeRewriteDialog: () => setRewriteDialogOpen(false),
    cancel,
    cancelDialogOpen,
    openCancelDialog: () => setCancelDialogOpen(true),
    closeCancelDialog: () => setCancelDialogOpen(false),
    dialogOpen,
    openDialog: () => setDialogOpen(true),
    closeDialog: () => setDialogOpen(false),
  };
}
