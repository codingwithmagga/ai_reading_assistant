import { useId } from "react";
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Typography,
} from "@mui/material";
import { Copy } from "./i18n";
import { useExtraction } from "./useExtraction";

/** Cancelling asks what happens to the notes extracted so far. */
export function CancelExtractionDialog({
  copy,
  extraction,
}: {
  copy: Copy;
  extraction: ReturnType<typeof useExtraction>;
}) {
  const titleId = useId();
  const { cancelDialogOpen, closeCancelDialog, cancel } = extraction;

  return (
    <Dialog
      open={cancelDialogOpen}
      onClose={closeCancelDialog}
      aria-labelledby={titleId}
      fullWidth
      maxWidth="sm"
    >
      <DialogTitle id={titleId}>{copy.cancelExtractionTitle}</DialogTitle>
      <DialogContent>
        <Typography>{copy.cancelExtractionText}</Typography>
      </DialogContent>
      <DialogActions>
        <Button onClick={closeCancelDialog}>{copy.cancelBack}</Button>
        <Button color="error" onClick={() => void cancel(false)}>
          {copy.cancelDiscardNotes}
        </Button>
        <Button variant="contained" onClick={() => void cancel(true)}>
          {copy.cancelKeepNotes}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
