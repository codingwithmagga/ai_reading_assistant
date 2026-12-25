import { FormEvent, useEffect, useRef, useState } from "react";
import {
  EntityListItem,
  EntityLookupResponse,
  ChapterOverviewResponse,
  getBookEntities,
  getChapterOverview,
  lookupBookEntity,
} from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { TextSelection, readTextSelection } from "./readerSelection";

interface UseReaderNotesOptions {
  bookId: string;
  position: number | null;
  /** Selected text is then searched in the whole book, not up to its own position. */
  wholeBook: boolean;
  copy: Copy;
}

export function useReaderNotes({
  bookId,
  position,
  wholeBook,
  copy,
}: UseReaderNotesOptions) {
  const [lookupTerm, setLookupTerm] = useState("");
  const [selectedTextPosition, setSelectedTextPosition] = useState<number | null>(
    null,
  );
  const [lookupResponse, setLookupResponse] =
    useState<EntityLookupResponse | null>(null);
  const [lookupError, setLookupError] = useState<string | null>(null);
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupEntityOptions, setLookupEntityOptions] = useState<
    EntityListItem[]
  >([]);
  const [chapterOverview, setChapterOverview] =
    useState<ChapterOverviewResponse | null>(null);
  const [chapterOverviewPosition, setChapterOverviewPosition] =
    useState<number | null>(null);
  const [chapterOverviewLoading, setChapterOverviewLoading] = useState(false);
  const [chapterOverviewError, setChapterOverviewError] = useState<string | null>(null);
  const [lookupEntityError, setLookupEntityError] = useState<string | null>(null);
  const [retryNotes, setRetryNotes] = useState(0);
  const lookupRequestId = useRef(0);
  const notesRequestId = useRef(0);
  const lookupInFlight = useRef(new Map<string, Promise<EntityLookupResponse>>());
  const notesInFlight = useRef(
    new Map<
      string,
      Promise<
        [
          PromiseSettledResult<EntityListItem[]>,
          PromiseSettledResult<ChapterOverviewResponse>,
        ]
      >
    >(),
  );
  const activeLookupPositionRef = useRef<number | null>(null);
  const lookupTermRef = useRef("");
  const copyRef = useRef(copy);
  const activeLookupPosition = selectedTextPosition ?? position;
  activeLookupPositionRef.current = activeLookupPosition;

  const visibleChapterOverview =
    chapterOverviewPosition === position ? chapterOverview : null;

  useEffect(() => {
    copyRef.current = copy;
  }, [copy]);

  useEffect(() => {
    lookupRequestId.current += 1;
    setLookupResponse(null);
    setLookupError(null);
    setLookupLoading(false);
  }, [position, copy]);

  useEffect(() => {
    setSelectedTextPosition(null);
  }, [position]);

  useEffect(() => {
    let active = true;
    const requestId = ++notesRequestId.current;
    if (position === null) {
      setLookupEntityOptions([]);
      setChapterOverview(null);
      setChapterOverviewPosition(null);
      setChapterOverviewError(null);
      setLookupEntityError(null);
      setChapterOverviewLoading(false);
      return () => {
        active = false;
      };
    }

    const requestPosition = position;
    const key = `${bookId}:${requestPosition}`;
    setChapterOverview(null);
    setChapterOverviewPosition(null);
    setLookupEntityOptions([]);
    setChapterOverviewLoading(true);
    setChapterOverviewError(null);
    setLookupEntityError(null);

    const timer = window.setTimeout(() => {
      let request = notesInFlight.current.get(key);
      if (!request) {
        request = Promise.allSettled([
          getBookEntities(bookId, requestPosition),
          getChapterOverview(bookId, requestPosition),
        ]);
        notesInFlight.current.set(key, request);
        void request.then(() => {
          if (notesInFlight.current.get(key) === request) {
            notesInFlight.current.delete(key);
          }
        });
      }

      void request.then(([entitiesResult, overviewResult]) => {
        if (!active || requestId !== notesRequestId.current) {
          return;
        }
        if (entitiesResult.status === "fulfilled") {
          setLookupEntityOptions(entitiesResult.value);
        } else {
          setLookupEntityOptions([]);
          setLookupEntityError(
            getErrorMessage(entitiesResult.reason, copyRef.current),
          );
        }
        if (overviewResult.status === "fulfilled") {
          setChapterOverview(overviewResult.value);
          setChapterOverviewPosition(requestPosition);
        } else {
          setChapterOverviewError(
            getErrorMessage(overviewResult.reason, copyRef.current),
          );
        }
        setChapterOverviewLoading(false);
      });
    }, 250);

    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [bookId, position, retryNotes]);

  async function performLookup(query: string, requestPosition: number | null) {
    const normalizedQuery = query.trim();
    if (!normalizedQuery) {
      lookupRequestId.current += 1;
      setLookupLoading(false);
      setLookupResponse(null);
      setLookupError(copy.emptySearchQuery);
      return;
    }
    if (requestPosition === null) {
      lookupRequestId.current += 1;
      setLookupLoading(false);
      setLookupResponse(null);
      setLookupError(copy.noLookupPosition);
      return;
    }

    const requestId = ++lookupRequestId.current;
    const key = `${bookId}:${requestPosition}:${normalizedQuery}`;
    setLookupLoading(true);
    setLookupError(null);
    setLookupResponse(null);
    try {
      let request = lookupInFlight.current.get(key);
      if (!request) {
        request = lookupBookEntity(bookId, normalizedQuery, requestPosition);
        lookupInFlight.current.set(key, request);
      }
      const response = await request;
      if (
        requestId === lookupRequestId.current &&
        activeLookupPositionRef.current === requestPosition &&
        lookupTermRef.current.trim() === normalizedQuery
      ) {
        setLookupResponse(response);
      }
    } catch (error) {
      if (
        requestId === lookupRequestId.current &&
        activeLookupPositionRef.current === requestPosition &&
        lookupTermRef.current.trim() === normalizedQuery
      ) {
        setLookupError(getErrorMessage(error, copyRef.current));
      }
    } finally {
      if (lookupInFlight.current.get(key)) {
        lookupInFlight.current.delete(key);
      }
      if (requestId === lookupRequestId.current) {
        setLookupLoading(false);
      }
    }
  }

  function submitLookup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void performLookup(lookupTerm, activeLookupPosition);
  }

  function changeLookupTerm(value: string) {
    lookupTermRef.current = value;
    lookupRequestId.current += 1;
    setLookupTerm(value);
    setSelectedTextPosition(null);
    setLookupResponse(null);
    setLookupError(null);
    setLookupLoading(false);
  }

  /** A chosen suggestion is searched at once, at the notes position. */
  function searchSuggestion(name: string) {
    changeLookupTerm(name);
    void performLookup(name, position);
  }

  /**
   * Fills the search field with selected text and returns the position to
   * search it at.
   *
   * @param positionLimit The latest position to search the selection at, or
   * null to use the position of the selected paragraph.
   */
  function applySelection(
    selection: TextSelection,
    positionLimit: number | null,
  ): number {
    const selectionPosition =
      positionLimit === null
        ? selection.position
        : Math.min(selection.position, positionLimit);
    const searchPosition =
      wholeBook && position !== null ? position : selectionPosition;
    lookupRequestId.current += 1;
    lookupTermRef.current = selection.term;
    setLookupTerm(selection.term);
    setSelectedTextPosition(wholeBook ? null : searchPosition);
    setLookupResponse(null);
    setLookupError(null);
    setLookupLoading(false);
    return searchPosition;
  }

  function captureSelectedText(
    container: HTMLElement | null,
    positionLimit: number | null,
  ) {
    const selection = readTextSelection(window.getSelection(), container);
    if (selection) {
      applySelection(selection, positionLimit);
    }
  }

  function lookUpSelection(
    selection: TextSelection,
    positionLimit: number | null,
  ) {
    void performLookup(selection.term, applySelection(selection, positionLimit));
  }

  function clearLookup() {
    lookupRequestId.current += 1;
    lookupTermRef.current = "";
    setLookupTerm("");
    setSelectedTextPosition(null);
    setLookupResponse(null);
    setLookupError(null);
    setLookupLoading(false);
  }

  function clearChapterOverviewError() {
    setChapterOverviewError(null);
    setLookupEntityError(null);
  }

  return {
    lookupTerm,
    lookupEntityOptions,
    selectedTextPosition,
    lookupResponse,
    lookupError,
    lookupLoading,
    activeLookupPosition,
    submitLookup,
    changeLookupTerm,
    clearLookup,
    searchSuggestion,
    retryLookup: () => void performLookup(lookupTerm, activeLookupPosition),
    captureSelectedText,
    lookUpSelection,
    chapterOverview: visibleChapterOverview,
    chapterOverviewLoading,
    chapterOverviewError,
    lookupEntityError,
    clearChapterOverviewError,
    retryChapterOverview: () => setRetryNotes((attempt) => attempt + 1),
  };
}
