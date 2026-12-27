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

/** Rewriting the summaries costs model calls, so it asks first. */
export function RewriteSummariesDialog({
  copy,
  extraction,
}: {
  copy: Copy;
  extraction: ReturnType<typeof useExtraction>;
}) {
  const titleId = useId();
  const { rewriteDialogOpen, closeRewriteDialog, rewriteSummaries } = extraction;

  return (
    <Dialog
      open={rewriteDialogOpen}
      onClose={closeRewriteDialog}
      aria-labelledby={titleId}
      fullWidth
      maxWidth="sm"
    >
      <DialogTitle id={titleId}>{copy.rewriteSummaries}</DialogTitle>
      <DialogContent>
        <Typography>{copy.rewriteSummariesConfirm}</Typography>
      </DialogContent>
      <DialogActions>
        <Button onClick={closeRewriteDialog}>{copy.cancel}</Button>
        <Button variant="contained" onClick={() => void rewriteSummaries()}>
          {copy.rewriteSummariesSubmit}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
