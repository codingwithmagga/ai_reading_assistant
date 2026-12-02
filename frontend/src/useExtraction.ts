import { FormEvent, useEffect, useRef, useState } from "react";
import {
  Book,
  Chapter,
  ExtractionJob,
  getBookJobs,
  getChapters,
  reExtractBook,
  startExtractionJob,
} from "./api";
import { Copy, getErrorMessage } from "./i18n";

const EXTRACTABLE_STATUSES = ["parsed", "extracting", "error", "ready"];

/** Owns a book's extraction job, the chosen chapter range, and job polling. */
export function useExtraction(book: Book, copy: Copy) {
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
  const isActive =
    job?.status === "pending" ||
    (job?.status === "running" && !interrupted);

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

  async function reExtract() {
    if (startingRef.current || !window.confirm(copy.reExtractConfirm)) {
      return;
    }

    startingRef.current = true;
    setStarting(true);
    setError(null);
    try {
      setJob(await reExtractBook(book.id));
      setChapterStart("0");
      setChapterLimit("all");
    } catch (requestError) {
      setError(
        `${copy.reExtractFailed} ${getErrorMessage(requestError, copy)}`,
      );
    } finally {
      startingRef.current = false;
      setStarting(false);
    }
  }

  function changeChapterStart(start: string) {
    setChapterStart(start);
    if (chapterLimit !== "all" && Number(chapterLimit) < Number(start)) {
      setChapterLimit("all");
    }
  }

  const canStart =
    !loading &&
    !isActive &&
    Boolean(chapters?.length) &&
    (book.status === "parsed" ||
      interrupted ||
      job?.status === "error" ||
      job?.status === "completed");
  const canReExtract =
    canStart && !starting && (job?.status === "completed" || job?.status === "error" || interrupted);
  const submitLabel = starting
    ? copy.extractionCheck
    : interrupted
      ? copy.resumeInterruptedExtraction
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
    changeChapterStart,
    setChapterLimit,
    submitExtraction,
    reExtract,
    canReExtract,
    dialogOpen,
    openDialog: () => setDialogOpen(true),
    closeDialog: () => setDialogOpen(false),
  };
}
