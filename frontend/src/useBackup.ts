import { FormEvent, useState } from "react";
import { getBackup, restoreBackup } from "./api";
import { Copy, getErrorMessage } from "./i18n";

export function useBackup(copy: Copy, onRestored: () => Promise<void>) {
  const [backupFile, setBackupFile] = useState<File | null>(null);
  const [backupBusy, setBackupBusy] = useState(false);
  const [backupError, setBackupError] = useState<string | null>(null);
  const [backupMessage, setBackupMessage] = useState<string | null>(null);

  async function downloadBackup() {
    setBackupBusy(true);
    setBackupError(null);
    setBackupMessage(null);
    try {
      const blob = await getBackup();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "reading-assistant-backup.json";
      link.click();
      URL.revokeObjectURL(url);
    } catch (error) {
      setBackupError(`${copy.backupDownloadFailed} ${getErrorMessage(error, copy)}`);
    } finally {
      setBackupBusy(false);
    }
  }

  async function submitBackup(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!backupFile || backupBusy || !window.confirm(copy.backupConfirm)) {
      return;
    }
    const form = event.currentTarget;
    setBackupBusy(true);
    setBackupError(null);
    setBackupMessage(null);
    try {
      await restoreBackup(backupFile);
      setBackupFile(null);
      form.reset();
      setBackupMessage(copy.backupSuccess);
      await onRestored();
    } catch (error) {
      setBackupError(`${copy.backupRestoreFailed} ${getErrorMessage(error, copy)}`);
    } finally {
      setBackupBusy(false);
    }
  }

  return {
    backupBusy,
    backupError,
    backupMessage,
    backupFile,
    setBackupFile,
    downloadBackup,
    submitBackup,
    dismissBackupError: () => setBackupError(null),
  };
}
