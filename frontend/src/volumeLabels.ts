import { LookupEntitySummary, VolumeLabel } from "./apiTypes";
import { Copy } from "./i18n";

/** "Band 2 (Titel)" for entries of an earlier volume, null for the current book. */
export function volumeText(copy: Copy, label: VolumeLabel): string | null {
  if (label.series_volume == null) {
    return null;
  }
  const volume = copy.volumeLabel.replace("{volume}", String(label.series_volume));
  return label.book_title ? `${volume} (${label.book_title})` : volume;
}

/** A position names its volume when it is not a position of the current book. */
export function positionText(
  copy: Copy,
  label: VolumeLabel,
  position: number,
): string {
  const text = `${copy.positionLabel} ${position + 1}`;
  const volume = volumeText(copy, label);
  return volume ? `${volume} · ${text}` : text;
}

export function isFromEarlierVolume(label: VolumeLabel): boolean {
  return label.series_volume != null;
}

/** Names carry their volume only in a series, where entries can span volumes. */
export function entryName(copy: Copy, entity: LookupEntitySummary, inSeries: boolean): string {
  if (!inSeries) {
    return entity.canonical_name;
  }
  return `${entity.canonical_name} (${volumeText(copy, entity) ?? copy.currentVolume})`;
}

/** Opens the passage of a note; its label tells which volume the passage is in. */
export type JumpToSource = (
  chapterId: string,
  position: number,
  volume: VolumeLabel,
) => void;
