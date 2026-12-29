import { Alert, Button, Card, CardContent, Typography } from "@mui/material";
import { AutomaticBackupStatus } from "./AutomaticBackupStatus";
import { Copy } from "./i18n";
import { ErrorNotice } from "./ErrorNotice";
import { StatusNotice } from "./StatusNotice";
import { useBackup } from "./useBackup";

export function BackupSection({
  copy,
  backup,
  uploading,
}: {
  copy: Copy;
  backup: ReturnType<typeof useBackup>;
  uploading: boolean;
}) {
  const {
    backupBusy,
    backupError,
    backupMessage,
    backupSkipped,
    backupFile,
    setBackupFile,
    downloadBackup,
    submitBackup,
    dismissBackupError,
  } = backup;

  return (
        <Card component="section" variant="outlined" aria-labelledby="backup-heading">
          <CardContent>
          <Typography component="h3" variant="h6" id="backup-heading">
            {copy.backupTitle}
          </Typography>
          <AutomaticBackupStatus copy={copy} />
          <Typography color="text.secondary" sx={{ mb: 2 }}>
            {copy.backupHelp}
          </Typography>
          <Button
            onClick={() => void downloadBackup()}
            disabled={backupBusy || uploading}
          >
            {backupBusy ? copy.backupWorking : copy.backupDownload}
          </Button>
          <form className="upload-form" onSubmit={submitBackup}>
            <Button
              component="label"
              htmlFor="backup-file"
              variant="outlined"
              disabled={backupBusy || uploading}
            >
              {copy.backupFile}
            </Button>
            <input
              id="backup-file"
              type="file"
              accept=".json,application/json"
              aria-label={copy.backupFile}
              hidden
              onChange={(event) =>
                setBackupFile(
                  (event.target as HTMLInputElement).files?.[0] ?? null,
                )
              }
              disabled={backupBusy || uploading}
            />
            <Button type="submit" variant="contained" disabled={!backupFile || backupBusy || uploading}>
              {copy.backupRestore}
            </Button>
          </form>
          {backupError && (
            <ErrorNotice copy={copy} message={backupError} onDismiss={dismissBackupError} />
          )}
          {backupSkipped && (
            <Alert severity="warning" variant="outlined" role="status" sx={{ mt: 2 }}>
              {backupSkipped.summary}
              <ul>
                {backupSkipped.reasons.map((reason, index) => (
                  // Two books can share title and reason.
                  <li key={`${index}-${reason}`}>{reason}</li>
                ))}
              </ul>
            </Alert>
          )}
          {backupMessage && (
            <StatusNotice sx={{ mt: 2 }}>{backupMessage}</StatusNotice>
          )}
          </CardContent>
        </Card>
  );
}
