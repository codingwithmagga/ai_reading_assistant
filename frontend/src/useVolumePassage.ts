import { useEffect, useState } from "react";
import { Chapter, ChapterContent, getChapterContent, getChapters } from "./api";
import { Copy, getErrorMessage } from "./i18n";

/** A passage of another volume, opened from a note about it. */
export interface VolumePassage {
  bookId: string;
  bookTitle: string | null;
  volume: number | null;
  chapterId: string;
  position: number;
}

/**
 * Loads the visited volume and owns which passage of it is shown. It neither reads
 * nor saves the reading progress of that volume.
 */
export function useVolumePassage(passage: VolumePassage, copy: Copy) {
  const { bookId } = passage;
  const [chapters, setChapters] = useState<Chapter[]>([]);
  const [content, setContent] = useState<ChapterContent | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [shown, setShown] = useState({
    chapterId: passage.chapterId,
    position: passage.position,
    // Differs from the passage once a layout change has to keep the reader's place.
    scrollPosition: passage.position,
  });
  const { chapterId } = shown;

  useEffect(() => {
    let active = true;
    getChapters(bookId).then(
      (loaded) => active && setChapters(loaded),
      (reason) => active && setError(getErrorMessage(reason, copy)),
    );
    return () => {
      active = false;
    };
  }, [bookId, copy, attempt]);

  useEffect(() => {
    let active = true;
    getChapterContent(bookId, chapterId).then(
      (loaded) => active && setContent(loaded),
      (reason) => active && setError(getErrorMessage(reason, copy)),
    );
    return () => {
      active = false;
    };
  }, [bookId, chapterId, copy, attempt]);

  function retry() {
    setError(null);
    setAttempt((current) => current + 1);
  }

  return {
    chapters,
    /** Null while the chapter of the shown passage loads. */
    content: content?.id === chapterId ? content : null,
    shown,
    error,
    retry,
    showPassage: (nextChapterId: string, position: number) => {
      if (error !== null) {
        // The same chapter would otherwise not be requested again.
        retry();
      }
      setShown({ chapterId: nextChapterId, position, scrollPosition: position });
    },
    scrollTo: (scrollPosition: number) =>
      setShown((current) => ({ ...current, scrollPosition })),
  };
}
