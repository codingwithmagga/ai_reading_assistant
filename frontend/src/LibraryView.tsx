import { Button, Card, CardActions, CardContent, Typography } from "@mui/material";
import { Book } from "./api";
import { Copy, getStatusLabel } from "./i18n";
import { BackupSection } from "./BackupSection";
import { ErrorNotice } from "./ErrorNotice";
import { ExtractionControls } from "./ExtractionControls";
import { StatusNotice } from "./StatusNotice";
import { UploadSection } from "./UploadSection";
import { useBackup } from "./useBackup";
import { useLibraryBooks } from "./useLibraryBooks";
import { useUpload } from "./useUpload";

export function LibraryView({
  copy,
  library,
  upload,
  backup,
  onOpen,
}: {
  copy: Copy;
  library: ReturnType<typeof useLibraryBooks>;
  upload: ReturnType<typeof useUpload>;
  backup: ReturnType<typeof useBackup>;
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
      <Typography component="h2" variant="h5" id="library-heading">
        {copy.library}
      </Typography>
      <BackupSection copy={copy} backup={backup} uploading={upload.uploading} />
      <UploadSection copy={copy} upload={upload} backupBusy={backup.backupBusy} />
      {deleteError && (
        <ErrorNotice
          copy={copy}
          message={deleteError}
          onDismiss={dismissDeleteError}
        />
      )}
      {deleteMessage && (
        <StatusNotice sx={{ mt: 2 }}>
          {deleteMessage}
        </StatusNotice>
      )}
      {booksLoading && (
        <StatusNotice loading sx={{ mt: 2 }}>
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
        <Typography className="empty-state" sx={{ mt: 2 }}>
          {copy.emptyLibrary}
        </Typography>
      ) : books.length > 0 ? (
        <ul className="book-list" aria-busy={booksLoading}>
          {books.map((book) => (
            <Card component="li" variant="outlined" className="book-card" key={book.id}>
              <CardContent className="book-card-copy" sx={{ flex: "1 1 auto" }}>
                <Typography component="h3" variant="h6">
                  {book.title}
                </Typography>
                {book.author && (
                  <Typography color="text.secondary">
                    {copy.author}: {book.author}
                  </Typography>
                )}
                <Typography color="text.secondary">
                  {copy.status}: {getStatusLabel(book.status, copy)}
                </Typography>
              </CardContent>
              {["parsed", "extracting", "error", "ready"].includes(
                book.status,
              ) && <ExtractionControls book={book} copy={copy} />}
              <CardActions sx={{ alignSelf: "center", flexShrink: 0 }}>
                <Button
                  variant="contained"
                  onClick={() => onOpen(book)}
                  disabled={book.status === "error" || backup.backupBusy}
                >
                  {copy.openBook}
                </Button>
                <Button
                  variant="outlined"
                  color="error"
                  onClick={() => void removeBook(book)}
                  disabled={deletingBookId !== null || backup.backupBusy || upload.uploading}
                >
                  {deletingBookId === book.id ? copy.deletingBook : copy.deleteBook}
                </Button>
              </CardActions>
            </Card>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
