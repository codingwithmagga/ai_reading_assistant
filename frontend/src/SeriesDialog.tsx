import { useId } from "react";
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
} from "@mui/material";
import { Book } from "./api";
import { Copy } from "./i18n";
import { ErrorNotice } from "./ErrorNotice";
import { NEW_SERIES, useBookSeries } from "./useBookSeries";

export function SeriesDialog({
  book,
  copy,
  series,
}: {
  book: Book;
  copy: Copy;
  series: ReturnType<typeof useBookSeries>;
}) {
  const titleId = useId();
  const {
    dialogOpen,
    closeDialog,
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
    dismissError,
    canSave,
    save,
    leaveSeries,
  } = series;

  return (
    <Dialog
      open={dialogOpen}
      onClose={saving ? undefined : closeDialog}
      aria-labelledby={titleId}
      fullWidth
      maxWidth="sm"
    >
      <DialogTitle id={titleId}>
        {copy.seriesDialogTitle}: {book.title}
      </DialogTitle>
      <form onSubmit={save}>
        <DialogContent className="extraction-form">
          {error && <ErrorNotice copy={copy} message={error} onDismiss={dismissError} />}
          <label htmlFor={`series-choice-${book.id}`}>{copy.series}</label>
          <select
            id={`series-choice-${book.id}`}
            value={seriesChoice}
            onChange={(event) => setSeriesChoice(event.target.value)}
            disabled={loading || saving}
          >
            {seriesList.map((item) => (
              <option key={item.id} value={item.id}>
                {item.name}
              </option>
            ))}
            <option value={NEW_SERIES}>{copy.newSeries}</option>
          </select>
          {seriesChoice === NEW_SERIES && (
            <>
              <label htmlFor={`series-name-${book.id}`}>{copy.seriesName}</label>
              <input
                id={`series-name-${book.id}`}
                type="text"
                maxLength={200}
                value={newName}
                onChange={(event) => setNewName(event.target.value)}
                disabled={saving}
              />
            </>
          )}
          <label htmlFor={`series-volume-${book.id}`}>{copy.seriesVolume}</label>
          <input
            id={`series-volume-${book.id}`}
            type="number"
            min={1}
            step={1}
            value={volume}
            onChange={(event) => setVolume(event.target.value)}
            disabled={saving}
          />
        </DialogContent>
        <DialogActions>
          {book.series_id !== null && (
            <Button color="error" onClick={leaveSeries} disabled={saving}>
              {copy.leaveSeries}
            </Button>
          )}
          <Button onClick={closeDialog} disabled={saving}>
            {copy.cancel}
          </Button>
          <Button type="submit" variant="contained" disabled={!canSave}>
            {copy.save}
          </Button>
        </DialogActions>
      </form>
    </Dialog>
  );
}
