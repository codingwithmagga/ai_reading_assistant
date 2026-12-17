import { FormEvent, useState } from "react";
import { ApiError, uploadBook } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { useBookKindChoice } from "./useBookKindChoice";

export function useUpload(copy: Copy, onUploaded: () => Promise<void>) {
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadMessage, setUploadMessage] = useState<string | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [importFailed, setImportFailed] = useState(false);
  const [retryFailed, setRetryFailed] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const kindFields = useBookKindChoice();
  const { choice: kindChoice, reset: resetKindChoice } = kindFields;

  async function submitUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedFile || !kindChoice || uploading) {
      return;
    }
    const form = event.currentTarget;
    setUploading(true);
    setUploadError(null);
    setUploadMessage(null);
    try {
      const uploadedBook = await uploadBook(selectedFile, retryFailed, kindChoice);
      if (uploadedBook.status === "error" && uploadedBook.error) {
        setImportFailed(true);
        setUploadError(copy.previousParsingFailed);
        return;
      }
      setUploadMessage(
        uploadedBook.reused ? copy.duplicateSuccess : copy.uploadSuccess,
      );
      setSelectedFile(null);
      setImportFailed(false);
      setRetryFailed(false);
      form.reset();
      resetKindChoice();
      setDialogOpen(false);
      await onUploaded();
    } catch (error) {
      if (error instanceof ApiError && error.code === "invalid_epub") {
        setImportFailed(true);
      }
      setUploadError(getErrorMessage(error, copy));
    } finally {
      setUploading(false);
    }
  }

  return {
    uploading,
    uploadError,
    uploadMessage,
    selectedFile,
    setSelectedFile,
    kindFields,
    importFailed,
    retryFailed,
    setRetryFailed,
    submitUpload,
    dismissUploadError: () => setUploadError(null),
    dialogOpen,
    openDialog: () => {
      setUploadMessage(null);
      setDialogOpen(true);
    },
    closeDialog: () => {
      resetKindChoice();
      setDialogOpen(false);
    },
  };
}
