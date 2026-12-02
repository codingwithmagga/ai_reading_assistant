import { FormEvent, useState } from "react";
import { getBackup, restoreBackup } from "./api";
import { Copy, getErrorMessage, getSkippedBookMessage } from "./i18n";

export function useBackup(copy: Copy, onRestored: () => Promise<void>) {
  const [backupFile, setBackupFile] = useState<File | null>(null);
  const [backupBusy, setBackupBusy] = useState(false);
  const [backupError, setBackupError] = useState<string | null>(null);
  const [backupMessage, setBackupMessage] = useState<string | null>(null);
  const [backupSkipped, setBackupSkipped] = useState<{
    summary: string;
    reasons: string[];
  } | null>(null);

  async function downloadBackup() {
    setBackupBusy(true);
    setBackupError(null);
    setBackupMessage(null);
    setBackupSkipped(null);
    try {
      const { blob, skippedBooks } = await getBackup();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = "reading-assistant-backup.json";
      link.click();
      URL.revokeObjectURL(url);
      if (skippedBooks) {
        const hidden = skippedBooks.count - skippedBooks.books.length;
        setBackupSkipped({
          summary: copy.backupSkippedSummary.replace("{count}", String(skippedBooks.count)),
          reasons: [
            ...skippedBooks.books.map((book) => getSkippedBookMessage(book, copy)),
            ...(hidden > 0
              ? [copy.backupSkippedMore.replace("{count}", String(hidden))]
              : []),
          ],
        });
      }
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
    backupSkipped,
    backupFile,
    setBackupFile,
    downloadBackup,
    submitBackup,
    dismissBackupError: () => setBackupError(null),
  };
}
