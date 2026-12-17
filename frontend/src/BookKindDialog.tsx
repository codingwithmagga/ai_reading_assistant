import { useId } from "react";
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
} from "@mui/material";
import { Book } from "./api";
import { BookKindFields } from "./BookKindFields";
import { ErrorNotice } from "./ErrorNotice";
import { Copy } from "./i18n";
import { useBookKind } from "./useBookKind";

export function BookKindDialog({
  book,
  copy,
  bookKind,
}: {
  book: Book;
  copy: Copy;
  bookKind: ReturnType<typeof useBookKind>;
}) {
  const titleId = useId();
  const {
    dialogOpen,
    closeDialog,
    fields,
    needsReExtraction,
    saving,
    error,
    dismissError,
    canSave,
    save,
  } = bookKind;

  return (
    <Dialog
      open={dialogOpen}
      onClose={saving ? undefined : closeDialog}
      aria-labelledby={titleId}
      fullWidth
      maxWidth="sm"
    >
      <DialogTitle id={titleId}>
        {copy.bookKindDialogTitle}: {book.title}
      </DialogTitle>
      <form onSubmit={save}>
        <DialogContent className="upload-fields">
          {error && <ErrorNotice copy={copy} message={error} onDismiss={dismissError} />}
          {needsReExtraction && (
            <Alert severity="warning">{copy.bookKindNeedsReExtraction}</Alert>
          )}
          <BookKindFields
            copy={copy}
            idPrefix={`book-kind-${book.id}`}
            kind={fields.kind}
            subject={fields.subject}
            onKindChange={fields.changeKind}
            onSubjectChange={fields.setSubject}
            disabled={saving}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={closeDialog} disabled={saving}>
            {copy.cancel}
          </Button>
          <Button
            type="submit"
            variant="contained"
            color={needsReExtraction ? "error" : "primary"}
            disabled={!canSave}
          >
            {needsReExtraction ? copy.reExtractSubmit : copy.save}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
