import { useEffect, useState } from "react";
import { Alert, Typography } from "@mui/material";
import { AutomaticBackup, getAutomaticBackup } from "./api";
import { Copy, getAutomaticBackupError } from "./i18n";

function formatTime(timestamp: string, copy: Copy): string {
  return new Date(timestamp).toLocaleString(copy.locale, {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

/** When the last automatic backup was written, and why a later one failed. */
export function AutomaticBackupStatus({ copy }: { copy: Copy }) {
  const [backup, setBackup] = useState<AutomaticBackup | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let active = true;
    getAutomaticBackup().then(
      (status) => active && setBackup(status),
      () => active && setFailed(true),
    );
    return () => {
      active = false;
    };
  }, []);

  if (failed) {
    return (
      <Alert severity="warning" variant="outlined" sx={{ mb: 2 }}>
        {copy.automaticBackupUnknown}
      </Alert>
    );
  }
  if (backup === null) {
    return null;
  }
  if (!backup.enabled) {
    return (
      <Typography color="text.secondary" sx={{ mb: 2 }}>
        {copy.automaticBackupOff}
      </Typography>
    );
  }
  const lastSuccess =
    backup.last_success_at === null
      ? copy.automaticBackupNone
      : copy.automaticBackupLast.replace("{time}", formatTime(backup.last_success_at, copy));
  return (
    <>
      <Typography sx={{ mb: 2 }}>{lastSuccess}</Typography>
      {backup.last_error !== null && backup.last_error_at !== null && (
        <Alert severity="error" variant="outlined" sx={{ mb: 2 }}>
          {copy.automaticBackupFailed.replace("{time}", formatTime(backup.last_error_at, copy))}{" "}
          {getAutomaticBackupError(backup.last_error, copy)}
        </Alert>
      )}
    </>
  );
}
