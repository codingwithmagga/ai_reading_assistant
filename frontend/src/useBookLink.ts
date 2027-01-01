import { useCallback, useEffect, useState } from "react";
import { Book } from "./api";

const BOOK_PARAMETER = "book";

type BookLinkProblem = "linkedBookNotFound" | "linkedBookUnreadable";

function getLinkedBookId(): string | null {
  return new URLSearchParams(window.location.search).get(BOOK_PARAMETER);
}

function removeBookParameter() {
  const url = new URL(window.location.href);
  if (!url.searchParams.has(BOOK_PARAMETER)) {
    return;
  }
  url.searchParams.delete(BOOK_PARAMETER);
  window.history.replaceState(window.history.state, "", url);
}

/**
 * Opens the book named in the address (`/?book=<id>`) once the library is loaded.
 *
 * The parameter stays while that book is open, so a reload returns to it.
 */
export function useBookLink(
  books: Book[],
  booksLoaded: boolean,
  openBook: (book: Book) => void,
) {
  const [pendingBookId, setPendingBookId] = useState(getLinkedBookId);
  const [problem, setProblem] = useState<BookLinkProblem | null>(null);

  useEffect(() => {
    if (pendingBookId === null || !booksLoaded) {
      return;
    }
    setPendingBookId(null);
    const book = books.find((candidate) => candidate.id === pendingBookId);
    if (book && book.status !== "error") {
      openBook(book);
      return;
    }
    removeBookParameter();
    setProblem(book ? "linkedBookUnreadable" : "linkedBookNotFound");
  }, [pendingBookId, books, booksLoaded, openBook]);

  const clear = useCallback(() => {
    removeBookParameter();
    setProblem(null);
  }, []);

  return { problem, clear };
}
