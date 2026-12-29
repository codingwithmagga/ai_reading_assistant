import { NoteImage, Summary, VolumeLabel } from "./apiTypes";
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

const IMAGE_MARKER = / *\[\[Bild:(\d+)\]\]/g;

/** A summary's text where images cannot be shown, such as a preview or a text export. */
export function withoutImageMarkers(text: string): string {
  return text.replace(IMAGE_MARKER, "").replace(/\n\s*\n\s*/g, "\n\n").trim();
}

/** The paragraphs of a summary, each with the images marked in it. */
export function illustratedParagraphs({
  text,
  images = [],
}: Pick<Summary, "text" | "images">): { text: string; images: NoteImage[] }[] {
  return text.split(/\n\s*\n/).map((paragraph) => ({
    text: withoutImageMarkers(paragraph),
    images: [...paragraph.matchAll(IMAGE_MARKER)].flatMap(([, position]) =>
      images.filter((image) => image.position === Number(position)),
    ),
  }));
}
