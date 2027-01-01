import { useCallback, useEffect, useRef, useState } from "react";
import { Book, deleteBook, getBooks } from "./api";
import { Copy, getErrorMessage } from "./i18n";

export function useLibraryBooks(copy: Copy) {
  const [books, setBooks] = useState<Book[]>([]);
  const booksRequestId = useRef(0);
  const [booksLoading, setBooksLoading] = useState(true);
  const [booksLoaded, setBooksLoaded] = useState(false);
  const [booksError, setBooksError] = useState<string | null>(null);
  const [deletingBookId, setDeletingBookId] = useState<string | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [deleteMessage, setDeleteMessage] = useState<string | null>(null);

  const refreshBooks = useCallback(async () => {
    const requestId = ++booksRequestId.current;
    setBooksLoading(true);
    setBooksError(null);
    try {
      const currentBooks = await getBooks();
      if (requestId === booksRequestId.current) {
        setBooks(currentBooks);
        setBooksLoaded(true);
      }
    } catch (error) {
      if (requestId === booksRequestId.current) {
        setBooksError(getErrorMessage(error, copy));
      }
    } finally {
      if (requestId === booksRequestId.current) {
        setBooksLoading(false);
      }
    }
  }, [copy]);

  useEffect(() => {
    void refreshBooks();
  }, [refreshBooks]);

  async function removeBook(book: Book) {
    if (!window.confirm(copy.deleteBookConfirm)) {
      return;
    }
    setDeletingBookId(book.id);
    setDeleteError(null);
    setDeleteMessage(null);
    try {
      await deleteBook(book.id);
      setDeleteMessage(copy.deleteBookSuccess);
      await refreshBooks();
    } catch (error) {
      setDeleteError(`${copy.deleteBookFailed} ${getErrorMessage(error, copy)}`);
    } finally {
      setDeletingBookId(null);
    }
  }

  return {
    books,
    booksLoading,
    booksLoaded,
    booksError,
    refreshBooks,
    dismissBooksError: () => setBooksError(null),
    removeBook,
    deletingBookId,
    deleteError,
    deleteMessage,
    dismissDeleteError: () => setDeleteError(null),
  };
}
