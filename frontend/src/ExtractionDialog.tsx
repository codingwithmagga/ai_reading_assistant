import { useId } from "react";
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Typography,
} from "@mui/material";
import { Book } from "./api";
import { Copy } from "./i18n";
import { ErrorNotice } from "./ErrorNotice";
import { useExtraction } from "./useExtraction";

export function ExtractionDialog({
  book,
  copy,
  extraction,
}: {
  book: Book;
  copy: Copy;
  extraction: ReturnType<typeof useExtraction>;
}) {
  const titleId = useId();
  const {
    chapters,
    chapterStart,
    chapterLimit,
    resumeFrom,
    changeChapterStart,
    setChapterLimit,
    submitExtraction,
    canStart,
    submitLabel,
    starting,
    error,
    dismissError,
    dialogOpen,
    closeDialog,
  } = extraction;

  return (
    <Dialog
      open={dialogOpen}
      onClose={starting ? undefined : closeDialog}
      aria-labelledby={titleId}
      fullWidth
      maxWidth="sm"
    >
      <DialogTitle id={titleId}>
        {copy.extractNotes}: {book.title}
      </DialogTitle>
      <form onSubmit={submitExtraction}>
        <DialogContent className="extraction-form">
          {error && (
            <ErrorNotice copy={copy} message={error} onDismiss={dismissError} />
          )}
          {resumeFrom !== null ? (
            <>
              <span id={`extraction-resume-${book.id}`}>{copy.extractionResumeFrom}</span>
              <Typography variant="body1" aria-labelledby={`extraction-resume-${book.id}`}>
                {resumeFrom}
              </Typography>
            </>
          ) : (
            <>
              <label htmlFor={`extraction-start-${book.id}`}>
                {copy.extractionFrom}
              </label>
              <select
                id={`extraction-start-${book.id}`}
                value={chapterStart}
                onChange={(event) => changeChapterStart(event.target.value)}
                disabled={starting}
              >
                {chapters?.map((chapter) => (
                  <option key={chapter.id} value={chapter.index}>
                    {chapter.title ?? `${copy.chapter} ${chapter.index + 1}`}
                  </option>
                ))}
              </select>
            </>
          )}
          <label htmlFor={`extraction-limit-${book.id}`}>
            {copy.extractionThrough}
          </label>
          <select
            id={`extraction-limit-${book.id}`}
            value={chapterLimit}
            onChange={(event) => setChapterLimit(event.target.value)}
            disabled={starting}
          >
            <option value="all">{copy.allChapters}</option>
            {chapters
              ?.filter((chapter) => chapter.index >= Number(chapterStart))
              .map((chapter) => (
                <option key={chapter.id} value={chapter.index}>
                  {chapter.title ?? `${copy.chapter} ${chapter.index + 1}`}
                </option>
              ))}
          </select>
          <Typography variant="body2" color="text.secondary">
            {copy.extractionRangeWarning}
          </Typography>
        </DialogContent>
        <DialogActions>
          <Button onClick={closeDialog} disabled={starting}>
            {copy.cancel}
          </Button>
          <Button type="submit" variant="contained" disabled={!canStart || starting}>
            {submitLabel}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
