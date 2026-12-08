import { Summary, VolumeLabel } from "./apiTypes";
import { isFromEarlierVolume } from "./volumeLabels";

/** The current book's summary; earlier volumes only add context. */
export function currentSummary(summaries: Summary[]): Summary | undefined {
  return summaries.find((summary) => !isFromEarlierVolume(summary));
}

/**
 * Notes of the current book that the reader learned after its summary was written,
 * usually those of the chapter being read. Positions only compare within one book.
 */
export function notesSinceSummary<T extends VolumeLabel & { position: number }>(
  notes: T[],
  summaries: Summary[],
): T[] {
  const summary = currentSummary(summaries);
  return notes.filter(
    (note) =>
      !isFromEarlierVolume(note) && (!summary || note.position > summary.position),
  );
}

/** A short preview for collapsed lists. */
export function firstSentence(text: string): string {
  const match = text.match(/^.+?[.!?](?=\s|$)/s);
  return (match ? match[0] : text).trim();
}
