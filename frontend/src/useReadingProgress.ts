import { RefObject, useEffect, useRef, useState } from "react";
import { saveReadingProgress } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { useReaderPosition } from "./useReaderPosition";

/** Saves are routine; only an unusually slow one is worth a notice. */
const SLOW_SAVE_MS = 2000;

/** The position of the topmost paragraph visible in the scroll container. */
export function findFirstVisiblePosition(container: HTMLElement): number | null {
  const containerBounds = container.getBoundingClientRect();
  const firstVisible = Array.from(
    container.querySelectorAll<HTMLElement>("[data-reading-position]"),
  )
    .filter((paragraph) => {
      const bounds = paragraph.getBoundingClientRect();
      return (
        bounds.bottom > containerBounds.top &&
        bounds.top < containerBounds.bottom
      );
    })
    .sort(
      (left, right) =>
        left.getBoundingClientRect().top - right.getBoundingClientRect().top,
    )[0];
  const position = Number(firstVisible?.dataset.readingPosition);
  return Number.isInteger(position) ? position : null;
}

/** Restores the shown position, then tracks scrolling and saves progress. */
export function useReadingProgress({
  bookId,
  copy,
  position,
  scrollContainer,
}: {
  bookId: string;
  copy: Copy;
  position: ReturnType<typeof useReaderPosition>;
  scrollContainer: RefObject<HTMLDivElement>;
}) {
  const {
    chapterContent,
    chapterLoading,
    currentPosition,
    latestPosition,
    readyToTrack,
    restorePosition,
    selectedChapterId,
    sourcePosition,
    setCurrentPosition,
    setReadyToTrack,
    setRestorePosition,
  } = position;
  const [progressError, setProgressError] = useState<string | null>(null);
  const [savingSlowly, setSavingSlowly] = useState(false);
  const [retrySave, setRetrySave] = useState(0);
  const progressQueue = useRef<Promise<void>>(Promise.resolve());
  const restoredScrollTop = useRef<number | null>(null);
  const copyRef = useRef(copy);

  useEffect(() => {
    copyRef.current = copy;
  }, [copy]);

  useEffect(() => {
    if (
      !chapterContent ||
      // The text is not rendered while another chapter loads.
      chapterLoading ||
      restorePosition === null ||
      chapterContent.id !== selectedChapterId
    ) {
      return;
    }
    const target = document.getElementById(`paragraph-${restorePosition}`);
    // An animated scroll would be observed halfway and track earlier text.
    target?.scrollIntoView?.({ block: "start", behavior: "instant" });
    // That also moves the page; only the text box should end up scrolled.
    window.scrollTo({ top: 0, behavior: "instant" });
    restoredScrollTop.current = scrollContainer.current?.scrollTop ?? null;
    setRestorePosition(null);
    setReadyToTrack(true);
  }, [
    chapterContent,
    chapterLoading,
    restorePosition,
    scrollContainer,
    selectedChapterId,
    setReadyToTrack,
    setRestorePosition,
  ]);

  useEffect(() => {
    const container = scrollContainer.current;
    if (
      !container ||
      !chapterContent ||
      !readyToTrack ||
      sourcePosition !== null
    ) {
      return;
    }
    const paragraphs = container.querySelectorAll<HTMLElement>(
      "[data-reading-position]",
    );
    if (typeof IntersectionObserver === "undefined") {
      return;
    }
    const observer = new IntersectionObserver(
      () => {
        // Until the reader scrolls, earlier text may remain visible above the
        // restored paragraph, for example at the end of a chapter.
        if (container.scrollTop === restoredScrollTop.current) {
          return;
        }
        restoredScrollTop.current = null;
        const position = findFirstVisiblePosition(container);
        if (position !== null) {
          latestPosition.current = position;
          setCurrentPosition(position);
        }
      },
      { root: container, threshold: 0.1 },
    );
    paragraphs.forEach((paragraph) => observer.observe(paragraph));
    return () => observer.disconnect();
  }, [
    chapterContent,
    latestPosition,
    readyToTrack,
    scrollContainer,
    setCurrentPosition,
    sourcePosition,
  ]);

  useEffect(() => {
    if (!readyToTrack || currentPosition === null) {
      return;
    }
    const positionToSave = currentPosition;
    const timer = window.setTimeout(() => {
      progressQueue.current = progressQueue.current
        .then(async () => {
          const slowNotice = window.setTimeout(
            () => setSavingSlowly(true),
            SLOW_SAVE_MS,
          );
          try {
            await saveReadingProgress(bookId, positionToSave);
          } finally {
            window.clearTimeout(slowNotice);
            setSavingSlowly(false);
          }
          if (latestPosition.current === positionToSave) {
            setProgressError(null);
          }
        })
        .catch((error: unknown) => {
          if (latestPosition.current === positionToSave) {
            setProgressError(getErrorMessage(error, copyRef.current));
          }
        });
    }, 500);
    return () => window.clearTimeout(timer);
  }, [bookId, currentPosition, latestPosition, readyToTrack, retrySave]);

  return {
    progressError,
    savingSlowly,
    dismissProgressError: () => setProgressError(null),
    retryProgressSave: () => {
      setProgressError(null);
      setRetrySave((attempt) => attempt + 1);
    },
  };
}
