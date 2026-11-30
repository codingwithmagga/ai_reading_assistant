import { useCallback, useEffect, useRef, useState } from "react";
import {
  Chapter,
  ChapterContent,
  getChapterContent,
  getChapters,
  getReadingProgress,
} from "./api";
import { Copy, getErrorMessage } from "./i18n";

/** Loads the book and owns which chapter and reading position are shown. */
export function useReaderPosition({
  bookId,
  copy,
  onChapterShown,
}: {
  bookId: string;
  copy: Copy;
  /** Must be stable: it is a dependency of the initial load. */
  onChapterShown: (chapterId: string) => void;
}) {
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [selectedChapterId, setSelectedChapterId] = useState<string | null>(null);
  const [chapterContent, setChapterContent] = useState<ChapterContent | null>(null);
  const [currentPosition, setCurrentPosition] = useState<number | null>(null);
  const [readerLoading, setReaderLoading] = useState(true);
  const [chapterLoading, setChapterLoading] = useState(false);
  const [readerError, setReaderError] = useState<string | null>(null);
  const [readyToTrack, setReadyToTrack] = useState(false);
  const [restorePosition, setRestorePosition] = useState<number | null>(null);
  // A visited source passage is shown without becoming the reading position.
  const [sourcePosition, setSourcePosition] = useState<number | null>(null);
  const [retryReader, setRetryReader] = useState(0);
  const latestPosition = useRef<number | null>(null);

  useEffect(() => {
    let active = true;
    void (async () => {
      if (!bookId) {
        setReaderError(copy.apiError);
        setReaderLoading(false);
        return;
      }
      try {
        const chapterList = await getChapters(bookId);
        if (!active) {
          return;
        }
        setChapters(chapterList);
        if (chapterList.length === 0) {
          setReaderLoading(false);
          return;
        }

        const savedProgress = await getReadingProgress(bookId);
        if (!active) {
          return;
        }

        const savedPosition = savedProgress.current_position;
        const initialChapter =
          savedPosition === null
            ? chapterList[0]
            : chapterList.find(
                (chapter) =>
                  savedPosition >= chapter.start_position &&
                  savedPosition <= chapter.end_position,
              ) ?? chapterList[0];
        const initialPosition = savedPosition ?? initialChapter.start_position;
        setSelectedChapterId(initialChapter.id);
        onChapterShown(initialChapter.id);
        latestPosition.current = initialPosition;
        setCurrentPosition(initialPosition);
        setRestorePosition(initialPosition);
        setSourcePosition(null);
      } catch (error) {
        if (active) {
          setReaderError(getErrorMessage(error, copy));
        }
      } finally {
        if (active) {
          setReaderLoading(false);
        }
      }
    })();

    return () => {
      active = false;
    };
  }, [bookId, copy, onChapterShown, retryReader]);

  useEffect(() => {
    if (!selectedChapterId) {
      return;
    }

    let active = true;
    setChapterLoading(true);
    void (async () => {
      try {
        const chapter = await getChapterContent(bookId, selectedChapterId);
        if (!active) {
          return;
        }
        setChapterContent(chapter);
      } catch (error) {
        if (active) {
          setReaderError(getErrorMessage(error, copy));
        }
      } finally {
        if (active) {
          setChapterLoading(false);
        }
      }
    })();

    return () => {
      active = false;
    };
  }, [bookId, copy, selectedChapterId]);

  const showPosition = useCallback(
    (chapterId: string, position: number) => {
      latestPosition.current = position;
      setCurrentPosition(position);
      setRestorePosition(position);
      setSourcePosition(null);
      setSelectedChapterId(chapterId);
      onChapterShown(chapterId);
      setReadyToTrack(false);
      setReaderError(null);
    },
    [onChapterShown],
  );

  /** Shows a source passage and leaves the reading position unchanged. */
  const showSource = useCallback((chapterId: string, position: number) => {
    setSourcePosition(position);
    setRestorePosition(position);
    setSelectedChapterId(chapterId);
    setReaderError(null);
  }, []);

  function returnToReadingPosition() {
    const readingPosition = latestPosition.current;
    const chapter = chapters.find(
      (item) =>
        readingPosition !== null &&
        item.start_position <= readingPosition &&
        readingPosition <= item.end_position,
    );
    if (chapter && readingPosition !== null) {
      showPosition(chapter.id, readingPosition);
    }
  }

  /** Restores the shown position after the reader text was mounted anew. */
  const restoreShownPosition = useCallback(() => {
    if (sourcePosition !== null) {
      setRestorePosition(sourcePosition);
      return;
    }
    setRestorePosition(latestPosition.current);
    setReadyToTrack(false);
  }, [sourcePosition]);

  return {
    chapters,
    selectedChapterId,
    chapterContent,
    currentPosition,
    setCurrentPosition,
    latestPosition,
    readerLoading,
    chapterLoading,
    readerError,
    dismissReaderError: () => setReaderError(null),
    retryReaderLoad: () => {
      setReaderError(null);
      setRetryReader((attempt) => attempt + 1);
    },
    readyToTrack,
    setReadyToTrack,
    restorePosition,
    setRestorePosition,
    sourcePosition,
    showPosition,
    showSource,
    returnToReadingPosition,
    restoreShownPosition,
  };
}
