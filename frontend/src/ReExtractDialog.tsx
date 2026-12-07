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
import { ChapterRangeFields } from "./ChapterRangeFields";
import { Copy } from "./i18n";
import { useExtraction } from "./useExtraction";

/** Re-extraction discards the notes of the chosen chapter range first. */
export function ReExtractDialog({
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
    reExtractDialogOpen,
    reExtractStart,
    reExtractLimit,
    changeReExtractStart,
    setReExtractLimit,
    closeReExtractDialog,
    reExtract,
    starting,
  } = extraction;

  return (
    <Dialog
      open={reExtractDialogOpen}
      onClose={starting ? undefined : closeReExtractDialog}
      aria-labelledby={titleId}
      fullWidth
      maxWidth="sm"
    >
      <DialogTitle id={titleId}>{copy.reExtractNotes}</DialogTitle>
      <DialogContent className="extraction-form">
        <ChapterRangeFields
          idPrefix={`re-extraction-${book.id}`}
          copy={copy}
          chapters={chapters}
          start={reExtractStart}
          limit={reExtractLimit}
          onStartChange={changeReExtractStart}
          onLimitChange={setReExtractLimit}
          disabled={starting}
        />
        <Typography variant="body2" color="text.secondary">
          {copy.reExtractConfirm}
        </Typography>
      </DialogContent>
      <DialogActions>
        <Button onClick={closeReExtractDialog} disabled={starting}>
          {copy.cancel}
        </Button>
        <Button
          color="error"
          variant="contained"
          onClick={() => void reExtract()}
          disabled={starting}
        >
          {copy.reExtractSubmit}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
