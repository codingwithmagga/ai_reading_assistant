import { Button, Typography } from "@mui/material";
import { Book } from "./api";
import { Copy } from "./i18n";
import { BookCard } from "./BookCard";
import { ErrorNotice } from "./ErrorNotice";
import { StatusNotice } from "./StatusNotice";
import { useLibraryBooks } from "./useLibraryBooks";

export function LibraryView({
  copy,
  library,
  uploading,
  uploadMessage,
  backupBusy,
  onOpen,
}: {
  copy: Copy;
  library: ReturnType<typeof useLibraryBooks>;
  uploading: boolean;
  uploadMessage: string | null;
  backupBusy: boolean;
  onOpen: (book: Book) => void;
}) {
  const {
    books,
    booksLoading,
    booksError,
    refreshBooks,
    dismissBooksError,
    removeBook,
    deletingBookId,
    deleteError,
    deleteMessage,
    dismissDeleteError,
  } = library;

  return (
    <section aria-labelledby="library-heading" className="library">
      <h2 className="visually-hidden" id="library-heading">
        {copy.library}
      </h2>
      {deleteError && (
        <ErrorNotice
          copy={copy}
          message={deleteError}
          onDismiss={dismissDeleteError}
        />
      )}
      {deleteMessage && (
        <StatusNotice sx={{ mb: 2 }}>
          {deleteMessage}
        </StatusNotice>
      )}
      {uploadMessage && (
        <StatusNotice sx={{ mb: 2 }}>
          {uploadMessage}
        </StatusNotice>
      )}
      {booksLoading && (
        <StatusNotice loading sx={{ mb: 2 }}>
          {books.length > 0 ? copy.refreshingBooks : copy.loadingBooks}
        </StatusNotice>
      )}
      {booksError && (
        <ErrorNotice
          copy={copy}
          message={booksError}
          onDismiss={dismissBooksError}
        >
          <Button
            size="small"
            variant="outlined"
            onClick={() => void refreshBooks()}
            disabled={booksLoading}
          >
            {copy.retry}
          </Button>
        </ErrorNotice>
      )}
      {!booksLoading && !booksError && books.length === 0 ? (
        <Typography className="empty-state">
          {copy.emptyLibrary}
        </Typography>
      ) : books.length > 0 ? (
        <ul className="book-list" aria-busy={booksLoading}>
          {books.map((book) => (
            <BookCard
              key={book.id}
              book={book}
              copy={copy}
              onOpen={() => onOpen(book)}
              onDelete={() => void removeBook(book)}
              openDisabled={book.status === "error" || backupBusy}
              deleteDisabled={deletingBookId !== null || backupBusy || uploading}
              deleting={deletingBookId === book.id}
            />
          ))}
        </ul>
      ) : null}
    </section>
  );
}
