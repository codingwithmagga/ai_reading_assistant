import {
  RefObject,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { saveReadingProgress } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { useReaderPosition } from "./useReaderPosition";

/** Saves are routine; only an unusually slow one is worth a notice. */
const SLOW_SAVE_MS = 2000;

/** Space between the sticky header and a restored paragraph. */
const RESTORE_GAP_PX = 8;

/** The lower edge of the sticky reader header, which covers the page top. */
function getHeaderBottom(): number {
  return (
    document.querySelector(".reader-header")?.getBoundingClientRect().bottom ?? 0
  );
}

/** The position of the topmost paragraph visible below the reader header. */
export function findFirstVisiblePosition(container: HTMLElement): number | null {
  const top = getHeaderBottom();
  const firstVisible = Array.from(
    container.querySelectorAll<HTMLElement>("[data-reading-position]"),
  )
    .filter((paragraph) => {
      const bounds = paragraph.getBoundingClientRect();
      return bounds.bottom > top && bounds.top < window.innerHeight;
    })
    .sort(
      (left, right) =>
        left.getBoundingClientRect().top - right.getBoundingClientRect().top,
    )[0];
  const position = Number(firstVisible?.dataset.readingPosition);
  return Number.isInteger(position) ? position : null;
}

export function scrollToParagraph(position: number, isChapterStart: boolean) {
  const target = document.getElementById(`paragraph-${position}`);
  if (target) {
    target.style.scrollMarginTop = `${getHeaderBottom() + RESTORE_GAP_PX}px`;
    // An animated scroll would be observed halfway and track earlier text.
    target.scrollIntoView?.({ block: "start", behavior: "instant" });
  }
  if (isChapterStart) {
    // Keeps the chapter heading visible.
    window.scrollTo({ top: 0, behavior: "instant" });
  }
}

/** Restores the shown position, then tracks scrolling and saves progress. */
export function useReadingProgress({
  bookId,
  copy,
  position,
  textContainer,
  textShown,
}: {
  bookId: string;
  copy: Copy;
  position: ReturnType<typeof useReaderPosition>;
  textContainer: RefObject<HTMLDivElement>;
  /** False while another reader view replaces the book text. */
  textShown: boolean;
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
  const restoredScrollY = useRef<number | null>(null);
  const copyRef = useRef(copy);
  const heldPlace = useRef<{ paragraph: Element; top: number } | null>(null);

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
    scrollToParagraph(
      restorePosition,
      chapterContent.paragraphs[0]?.position === restorePosition,
    );
    restoredScrollY.current = window.scrollY;
    setRestorePosition(null);
    setReadyToTrack(true);
  }, [
    chapterContent,
    chapterLoading,
    restorePosition,
    selectedChapterId,
    setReadyToTrack,
    setRestorePosition,
  ]);

  useEffect(() => {
    const container = textContainer.current;
    if (
      !textShown ||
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
        if (window.scrollY === restoredScrollY.current) {
          return;
        }
        restoredScrollY.current = null;
        const position = findFirstVisiblePosition(container);
        if (position !== null) {
          latestPosition.current = position;
          setCurrentPosition(position);
        }
      },
      // Text behind the header no longer counts as visible.
      {
        rootMargin: `-${Math.round(getHeaderBottom())}px 0px 0px 0px`,
        threshold: [0, 0.1],
      },
    );
    paragraphs.forEach((paragraph) => observer.observe(paragraph));
    return () => observer.disconnect();
  }, [
    chapterContent,
    latestPosition,
    readyToTrack,
    setCurrentPosition,
    sourcePosition,
    textContainer,
    textShown,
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

  // Applies keepPlace() once the layout change has been rendered.
  useLayoutEffect(() => {
    const held = heldPlace.current;
    if (!held) {
      return;
    }
    heldPlace.current = null;
    window.scrollBy({
      top: held.paragraph.getBoundingClientRect().top - held.top,
      behavior: "instant",
    });
    restoredScrollY.current = window.scrollY;
  });

  /**
   * Call before a layout change that reflows the text: the topmost visible
   * paragraph stays where it is, and the reading position does not change.
   */
  function keepPlace() {
    const container = textContainer.current;
    if (!textShown || !container) {
      return;
    }
    const visiblePosition = findFirstVisiblePosition(container);
    const paragraph = container.querySelector(
      `[data-reading-position="${visiblePosition}"]`,
    );
    if (paragraph) {
      heldPlace.current = {
        paragraph,
        top: paragraph.getBoundingClientRect().top,
      };
    }
  }

  return {
    keepPlace,
    progressError,
    savingSlowly,
    dismissProgressError: () => setProgressError(null),
    retryProgressSave: () => {
      setProgressError(null);
      setRetrySave((attempt) => attempt + 1);
    },
  };
}
