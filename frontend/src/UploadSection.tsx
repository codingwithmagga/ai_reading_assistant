import { Button, Checkbox, FormControlLabel, Typography } from "@mui/material";
import { Copy } from "./i18n";
import { ErrorNotice } from "./ErrorNotice";
import { StatusNotice } from "./StatusNotice";
import { useUpload } from "./useUpload";

export function UploadSection({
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
    uploadMessage,
    selectedFile,
    setSelectedFile,
    retryFailed,
    setRetryFailed,
    submitUpload,
    dismissUploadError,
  } = upload;

  return (
    <>
        <form className="upload-form" onSubmit={submitUpload}>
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
              setSelectedFile(
                (event.target as HTMLInputElement).files?.[0] ?? null,
              )
            }
            disabled={uploading || backupBusy}
          />
          <FormControlLabel
            className="retry-parsing"
            control={
              <Checkbox
              checked={retryFailed}
              onChange={(event) => setRetryFailed(event.currentTarget.checked)}
              disabled={uploading || backupBusy}
              />
            }
            label={copy.retryFailedParsing}
          />
          <Button type="submit" variant="contained" disabled={!selectedFile || uploading || backupBusy}>
            {uploading ? copy.uploading : copy.upload}
          </Button>
          <Typography component="span" color="text.secondary" className="file-name">
            {selectedFile?.name ?? copy.noFile}
          </Typography>
        </form>

        {uploadError && (
          <ErrorNotice
            copy={copy}
            message={`${copy.uploadError} ${uploadError}`}
            onDismiss={dismissUploadError}
          />
        )}
        {uploadMessage && (
          <StatusNotice sx={{ mt: 2 }}>
            {uploadMessage}
          </StatusNotice>
        )}
    </>
  );
}
