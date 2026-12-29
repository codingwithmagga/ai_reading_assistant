import { TextField } from "@mui/material";

import { Chapter } from "./api";
import { Copy } from "./i18n";

/** The chapter selection of the reader headers. */
export function ChapterSelect({
  copy,
  chapters,
  selectedChapterId,
  onSelect,
}: {
  copy: Copy;
  chapters: Chapter[];
  selectedChapterId: string | null;
  onSelect: (chapter: Chapter) => void;
}) {
  return (
    <TextField
      select
      size="small"
      className="reader-chapter"
      label={copy.selectChapter}
      value={selectedChapterId ?? ""}
      onChange={(event) => {
        const chapter = chapters.find((item) => item.id === event.target.value);
        if (chapter) {
          onSelect(chapter);
        }
      }}
      slotProps={{
        select: { native: true },
        // The chapters can load after mounting, which MUI does not notice for the label.
        inputLabel: { shrink: true },
      }}
    >
      {chapters.map((chapter) => (
        <option key={chapter.id} value={chapter.id}>
          {chapter.title || `${copy.chapter} ${chapter.index + 1}`}
        </option>
      ))}
    </TextField>
  );
}
