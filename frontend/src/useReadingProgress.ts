import { RefObject, useEffect, useRef, useState } from "react";
import { saveReadingProgress } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { useReaderPosition } from "./useReaderPosition";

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
    currentPosition,
    latestPosition,
    readyToTrack,
    restorePosition,
    selectedChapterId,
    setCurrentPosition,
    setReadyToTrack,
    setRestorePosition,
  } = position;
  const [progressError, setProgressError] = useState<string | null>(null);
  const [savingProgress, setSavingProgress] = useState(false);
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
      restorePosition === null ||
      chapterContent.id !== selectedChapterId
    ) {
      return;
    }
    const target = document.getElementById(`paragraph-${restorePosition}`);
    // An animated scroll would be observed halfway and track earlier text.
    target?.scrollIntoView?.({ block: "start", behavior: "instant" });
    restoredScrollTop.current = scrollContainer.current?.scrollTop ?? null;
    setRestorePosition(null);
    setReadyToTrack(true);
  }, [
    chapterContent,
    restorePosition,
    scrollContainer,
    selectedChapterId,
    setReadyToTrack,
    setRestorePosition,
  ]);

  useEffect(() => {
    const container = scrollContainer.current;
    if (!container || !chapterContent || !readyToTrack) {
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
        const containerBounds = container.getBoundingClientRect();
        const visibleParagraphs = Array.from(paragraphs)
          .filter((paragraph) => {
            const bounds = paragraph.getBoundingClientRect();
            return (
              bounds.bottom > containerBounds.top &&
              bounds.top < containerBounds.bottom
            );
          })
          .sort(
            (left, right) =>
              left.getBoundingClientRect().top -
              right.getBoundingClientRect().top,
          );
        const firstVisible = visibleParagraphs[0];
        if (firstVisible instanceof HTMLElement) {
          const position = Number(firstVisible.dataset.readingPosition);
          if (Number.isInteger(position)) {
            latestPosition.current = position;
            setCurrentPosition(position);
          }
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
  ]);

  useEffect(() => {
    if (!readyToTrack || currentPosition === null) {
      return;
    }
    const positionToSave = currentPosition;
    const timer = window.setTimeout(() => {
      setSavingProgress(true);
      progressQueue.current = progressQueue.current
        .then(async () => {
          await saveReadingProgress(bookId, positionToSave);
          if (latestPosition.current === positionToSave) {
            setProgressError(null);
            setSavingProgress(false);
          }
        })
        .catch((error: unknown) => {
          if (latestPosition.current === positionToSave) {
            setProgressError(getErrorMessage(error, copyRef.current));
            setSavingProgress(false);
          }
        });
    }, 500);
    return () => window.clearTimeout(timer);
  }, [bookId, currentPosition, latestPosition, readyToTrack, retrySave]);

  return {
    progressError,
    savingProgress,
    dismissProgressError: () => setProgressError(null),
    retryProgressSave: () => {
      setProgressError(null);
      setRetrySave((attempt) => attempt + 1);
    },
  };
}
