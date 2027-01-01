import { Button, Typography } from "@mui/material";
import { Book } from "./api";
import { Copy } from "./i18n";
import { BookCard } from "./BookCard";
import { groupBooksBySeries } from "./bookGroups";
import { ErrorNotice } from "./ErrorNotice";
import { StatusNotice } from "./StatusNotice";
import { useLibraryBooks } from "./useLibraryBooks";

export function LibraryView({
  copy,
  library,
  uploading,
  uploadMessage,
  bookLinkError,
  onDismissBookLinkError,
  backupBusy,
  onOpen,
}: {
  copy: Copy;
  library: ReturnType<typeof useLibraryBooks>;
  uploading: boolean;
  uploadMessage: string | null;
  bookLinkError: string | null;
  onDismissBookLinkError: () => void;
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

  const groups = groupBooksBySeries(books);

  return (
    <section aria-labelledby="library-heading" className="library">
      <h2 className="visually-hidden" id="library-heading">
        {copy.library}
      </h2>
      {bookLinkError && (
        <ErrorNotice
          copy={copy}
          message={bookLinkError}
          onDismiss={onDismissBookLinkError}
        />
      )}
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
        groups.map((group) => {
          const hasSeries = groups.length > 1 || group.seriesId !== null;
          const headingId = `book-group-${group.seriesId ?? "none"}`;
          return (
            <section
              key={group.seriesId ?? "none"}
              className="book-group"
              aria-labelledby={hasSeries ? headingId : undefined}
            >
              {hasSeries && (
                <Typography
                  component="h3"
                  variant="subtitle1"
                  id={headingId}
                  className="book-group-title"
                >
                  {group.seriesName ?? copy.noSeries}
                </Typography>
              )}
              <ul className="book-list" aria-busy={booksLoading}>
                {group.books.map((book) => (
                  <BookCard
                    key={book.id}
                    book={book}
                    copy={copy}
                    onOpen={() => onOpen(book)}
                    onDelete={() => void removeBook(book)}
                    onSeriesChanged={() => void refreshBooks()}
                    onKindChanged={() => void refreshBooks()}
                    onJobPhaseChanged={() => void refreshBooks()}
                    openDisabled={book.status === "error" || backupBusy}
                    deleteDisabled={deletingBookId !== null || backupBusy || uploading}
                    deleting={deletingBookId === book.id}
                  />
                ))}
              </ul>
            </section>
          );
        })
      ) : null}
    </section>
  );
}
