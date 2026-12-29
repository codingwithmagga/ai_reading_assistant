import { Typography } from "@mui/material";
import { NoteImage, Summary, VolumeLabel } from "./api";
import { Copy } from "./i18n";
import { RichText } from "./RichText";
import { volumeText } from "./volumeLabels";

type IllustratedNote = VolumeLabel & { image?: NoteImage | null };

/** An image with its caption; the image belongs to the book `bookId`. */
export function NoteFigure({
  bookId,
  image,
  volume,
  copy,
}: {
  bookId: string;
  image: NoteImage;
  /** Names the earlier volume the image comes from. */
  volume?: string | null;
  copy: Copy;
}) {
  const caption = image.segments.filter((segment) => segment.caption);
  return (
    <figure className="note-figure">
      <RichText
        segments={image.segments.filter((segment) => !segment.caption)}
        bookId={bookId}
        copy={copy}
      />
      {(caption.length > 0 || volume) && (
        <figcaption>
          <RichText segments={caption} bookId={bookId} copy={copy} />
          {volume && ` (${volume})`}
        </figcaption>
      )}
    </figure>
  );
}

/**
 * The images the visible facts of an entry point to, each once and in reading order. Those
 * its summaries already show at their place are left out.
 */
export function NoteImages({
  bookId,
  facts,
  summaries,
  copy,
  headingLevel,
}: {
  bookId: string;
  facts: IllustratedNote[];
  summaries: Summary[];
  copy: Copy;
  headingLevel: 3 | 4;
}) {
  const illustrations = new Map<string, { bookId: string; image: NoteImage; note: VolumeLabel }>();
  for (const note of facts) {
    if (note.image) {
      // Positions only name an image within one book.
      const imageBookId = note.book_id ?? bookId;
      illustrations.set(`${imageBookId}-${note.image.position}`, {
        bookId: imageBookId,
        image: note.image,
        note,
      });
    }
  }
  for (const summary of summaries) {
    for (const { position } of summary.images ?? []) {
      illustrations.delete(`${summary.book_id ?? bookId}-${position}`);
    }
  }
  if (illustrations.size === 0) {
    return null;
  }
  const sorted = [...illustrations].sort(
    ([, left], [, right]) =>
      // Earlier volumes first; Infinity - Infinity is NaN, which "||" skips like 0.
      (left.note.series_volume ?? Infinity) - (right.note.series_volume ?? Infinity) ||
      left.image.position - right.image.position,
  );
  return (
    <div className="note-images">
      <Typography component={`h${headingLevel}`} variant="subtitle1">
        {copy.illustrations}
      </Typography>
      {sorted.map(([key, { bookId: imageBookId, image, note }]) => (
        <NoteFigure
          key={key}
          bookId={imageBookId}
          image={image}
          volume={volumeText(copy, note)}
          copy={copy}
        />
      ))}
    </div>
  );
}
