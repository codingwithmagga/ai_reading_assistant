import { FormEvent, useState } from "react";
import { uploadBook } from "./api";
import { Copy, getErrorMessage } from "./i18n";

export function useUpload(copy: Copy, onUploaded: () => Promise<void>) {
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadMessage, setUploadMessage] = useState<string | null>(null);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [retryFailed, setRetryFailed] = useState(false);

  async function submitUpload(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedFile || uploading) {
      return;
    }
    const form = event.currentTarget;
    setUploading(true);
    setUploadError(null);
    setUploadMessage(null);
    try {
      const uploadedBook = await uploadBook(selectedFile, retryFailed);
      if (uploadedBook.status === "error" && uploadedBook.error) {
        setUploadError(copy.previousParsingFailed);
        return;
      }
      setUploadMessage(
        uploadedBook.reused ? copy.duplicateSuccess : copy.uploadSuccess,
      );
      setSelectedFile(null);
      setRetryFailed(false);
      form.reset();
      await onUploaded();
    } catch (error) {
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
    retryFailed,
    setRetryFailed,
    submitUpload,
    dismissUploadError: () => setUploadError(null),
  };
}
