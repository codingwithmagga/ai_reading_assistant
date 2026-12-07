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
import { ChapterRangeFields } from "./ChapterRangeFields";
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
          ) : null}
          <ChapterRangeFields
            idPrefix={`extraction-${book.id}`}
            copy={copy}
            chapters={chapters}
            start={chapterStart}
            limit={chapterLimit}
            onStartChange={changeChapterStart}
            onLimitChange={setChapterLimit}
            disabled={starting}
            showStart={resumeFrom === null}
          />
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
