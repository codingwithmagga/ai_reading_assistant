import {
  Button,
  Checkbox,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControlLabel,
  Typography,
} from "@mui/material";
import { BookKindFields } from "./BookKindFields";
import { Copy } from "./i18n";
import { ErrorNotice } from "./ErrorNotice";
import { useUpload } from "./useUpload";

export function UploadDialog({
  copy,
  upload,
  backupBusy,
}: {
  copy: Copy;
  upload: ReturnType<typeof useUpload>;
  backupBusy: boolean;
}) {
  const {
    uploading,
    uploadError,
    selectedFile,
    setSelectedFile,
    kindFields,
    importFailed,
    retryFailed,
    setRetryFailed,
    submitUpload,
    dismissUploadError,
    dialogOpen,
    closeDialog,
  } = upload;

  return (
    <Dialog
      open={dialogOpen}
      onClose={uploading ? undefined : closeDialog}
      aria-labelledby="upload-heading"
      fullWidth
      maxWidth="sm"
    >
      <DialogTitle id="upload-heading">{copy.addBook}</DialogTitle>
      <form onSubmit={submitUpload}>
        <DialogContent className="upload-fields">
          {uploadError && (
            <ErrorNotice
              copy={copy}
              message={`${copy.uploadError} ${uploadError}`}
              onDismiss={dismissUploadError}
            />
          )}
          <Button
            component="label"
            htmlFor="book-file"
            variant="outlined"
            disabled={uploading || backupBusy}
          >
            {copy.chooseFile}
          </Button>
          <input
            id="book-file"
            type="file"
            accept=".epub,application/epub+zip"
            aria-label={copy.chooseFile}
            hidden
            onChange={(event) =>
              setSelectedFile(event.target.files?.[0] ?? null)
            }
            disabled={uploading || backupBusy}
          />
          <Typography color="text.secondary" className="file-name">
            {selectedFile?.name ?? copy.noFile}
          </Typography>
          <BookKindFields
            copy={copy}
            idPrefix="upload"
            kind={kindFields.kind}
            subject={kindFields.subject}
            onKindChange={kindFields.changeKind}
            onSubjectChange={kindFields.setSubject}
            disabled={uploading || backupBusy}
          />
          {importFailed && (
            <FormControlLabel
              control={
                <Checkbox
                  checked={retryFailed}
                  onChange={(event) => setRetryFailed(event.currentTarget.checked)}
                  disabled={uploading || backupBusy}
                />
              }
              label={copy.retryFailedParsing}
            />
          )}
        </DialogContent>
        <DialogActions>
          <Button onClick={closeDialog} disabled={uploading}>
            {copy.cancel}
          </Button>
          <Button
            type="submit"
            variant="contained"
            disabled={!selectedFile || !kindFields.choice || uploading || backupBusy}
          >
            {uploading ? copy.uploading : copy.upload}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
