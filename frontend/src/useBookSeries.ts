import { FormEvent, useRef, useState } from "react";
import {
  Book,
  Series,
  createSeries,
  getSeries,
  removeBookFromSeries,
  setBookSeries,
} from "./api";
import { Copy, getErrorMessage } from "./i18n";

export const NEW_SERIES = "new";

/** Owns the series dialog of one book: loading series, choosing, saving, and leaving. */
export function useBookSeries(book: Book, copy: Copy, onChanged: () => void) {
  const [dialogOpen, setDialogOpen] = useState(false);
  const [seriesList, setSeriesList] = useState<Series[]>([]);
  const [loading, setLoading] = useState(false);
  const [seriesChoice, setSeriesChoice] = useState(NEW_SERIES);
  const [newName, setNewName] = useState("");
  const [volume, setVolume] = useState("1");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const savingRef = useRef(false);

  async function openDialog() {
    setError(null);
    setNewName("");
    setVolume(String(book.series_volume ?? 1));
    setSeriesChoice(book.series_id ?? NEW_SERIES);
    setDialogOpen(true);
    setLoading(true);
    try {
      const loaded = await getSeries();
      setSeriesList(loaded);
      if (book.series_id === null && loaded.length > 0) {
        setSeriesChoice(loaded[0].id);
      }
    } catch (requestError) {
      setError(`${copy.seriesLoadFailed} ${getErrorMessage(requestError, copy)}`);
    } finally {
      setLoading(false);
    }
  }

  async function run(action: () => Promise<void>, failure: string) {
    if (savingRef.current) {
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setError(null);
    try {
      await action();
      setDialogOpen(false);
      onChanged();
    } catch (requestError) {
      setError(`${failure} ${getErrorMessage(requestError, copy)}`);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void run(async () => {
      let seriesId = seriesChoice;
      if (seriesChoice === NEW_SERIES) {
        const created = await createSeries(newName.trim());
        // Keep the new series selectable if the assignment below fails, e.g. on a taken volume.
        setSeriesList((current) => [...current, created]);
        setSeriesChoice(created.id);
        seriesId = created.id;
      }
      await setBookSeries(book.id, seriesId, Number(volume));
    }, copy.seriesSaveFailed);
  }

  function leaveSeries() {
    void run(async () => {
      await removeBookFromSeries(book.id);
    }, copy.seriesLeaveFailed);
  }

  const volumeNumber = Number(volume);
  const canSave =
    !loading &&
    !saving &&
    Number.isSafeInteger(volumeNumber) &&
    volumeNumber >= 1 &&
    (seriesChoice !== NEW_SERIES || newName.trim().length > 0);

  return {
    dialogOpen,
    openDialog: () => void openDialog(),
    closeDialog: () => setDialogOpen(false),
    seriesList,
    loading,
    seriesChoice,
    setSeriesChoice,
    newName,
    setNewName,
    volume,
    setVolume,
    saving,
    error,
    dismissError: () => setError(null),
    canSave,
    save,
    leaveSeries,
  };
}
