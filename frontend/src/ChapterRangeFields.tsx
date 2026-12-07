import { Chapter } from "./api";
import { Copy } from "./i18n";

/** Start and end chapter selects of an extraction range. */
export function ChapterRangeFields({
  idPrefix,
  copy,
  chapters,
  start,
  limit,
  onStartChange,
  onLimitChange,
  disabled,
  showStart = true,
}: {
  idPrefix: string;
  copy: Copy;
  chapters: Chapter[] | null;
  start: string;
  limit: string;
  onStartChange: (start: string) => void;
  onLimitChange: (limit: string) => void;
  disabled: boolean;
  /** A fixed start chapter is shown by the caller instead. */
  showStart?: boolean;
}) {
  const label = (chapter: Chapter) =>
    chapter.title ?? `${copy.chapter} ${chapter.index + 1}`;

  return (
    <>
      {showStart && (
        <>
          <label htmlFor={`${idPrefix}-start`}>{copy.extractionFrom}</label>
          <select
            id={`${idPrefix}-start`}
            value={start}
            onChange={(event) => onStartChange(event.target.value)}
            disabled={disabled}
          >
            {chapters?.map((chapter) => (
              <option key={chapter.id} value={chapter.index}>
                {label(chapter)}
              </option>
            ))}
          </select>
        </>
      )}
      <label htmlFor={`${idPrefix}-limit`}>{copy.extractionThrough}</label>
      <select
        id={`${idPrefix}-limit`}
        value={limit}
        onChange={(event) => onLimitChange(event.target.value)}
        disabled={disabled}
      >
        <option value="all">{copy.allChapters}</option>
        {chapters
          ?.filter((chapter) => chapter.index >= Number(start))
          .map((chapter) => (
            <option key={chapter.id} value={chapter.index}>
              {label(chapter)}
            </option>
          ))}
      </select>
    </>
  );
}
