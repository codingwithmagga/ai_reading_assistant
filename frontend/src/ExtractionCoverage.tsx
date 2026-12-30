import { useId, useState } from "react";
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Typography,
} from "@mui/material";
import { Book, ExtractionCoverageChapter } from "./api";
import { Copy } from "./i18n";
import { useExtraction } from "./useExtraction";
import { useExtractionCoverage } from "./useExtractionCoverage";

/** Only an untouched chapter shows 0 and only a completely extracted one 100. */
function extractedPercent(chapter: ExtractionCoverageChapter): number {
  const percent = (chapter.extracted_paragraph_count / chapter.paragraph_count) * 100;
  return percent > 0 ? Math.max(1, Math.floor(percent)) : 0;
}

function isComplete(chapter: ExtractionCoverageChapter): boolean {
  return chapter.extracted_paragraph_count === chapter.paragraph_count;
}

function isPartial(chapter: ExtractionCoverageChapter): boolean {
  return chapter.extracted_paragraph_count > 0 && !isComplete(chapter);
}

function coverageSummary(chapters: ExtractionCoverageChapter[], copy: Copy): string {
  const partial = chapters.filter(isPartial).length;
  const summary = copy.extractionCoverage
    .replace("{done}", String(chapters.filter(isComplete).length))
    .replace("{total}", String(chapters.length));
  return partial > 0
    ? `${summary}, ${copy.extractionCoveragePartialCount.replace("{count}", String(partial))}`
    : summary;
}

function chapterState(chapter: ExtractionCoverageChapter, copy: Copy): string {
  if (isComplete(chapter)) {
    return copy.extractionCoverageDone;
  }
  return isPartial(chapter)
    ? copy.extractionCoveragePartial.replace("{percent}", String(extractedPercent(chapter)))
    : copy.extractionCoverageOpen;
}

/** One segment per chapter, as wide as the chapter is long; it repeats the text next to it. */
function CoverageBar({ chapters }: { chapters: ExtractionCoverageChapter[] }) {
  return (
    <div className="coverage-bar" aria-hidden="true">
      {chapters.map((chapter) => (
        <span key={chapter.chapter_index} style={{ flexGrow: chapter.paragraph_count }}>
          <span style={{ width: `${extractedPercent(chapter)}%` }} />
        </span>
      ))}
    </div>
  );
}

/** Shows on the book card which parts of the book are extracted so far. */
export function ExtractionCoverage({
  book,
  copy,
  extraction,
}: {
  book: Book;
  copy: Copy;
  extraction: ReturnType<typeof useExtraction>;
}) {
  const [open, setOpen] = useState(false);
  const titleId = useId();
  const { chapters, failed } = useExtractionCoverage(
    book.id,
    extraction.job,
    extraction.supported && !extraction.loading,
  );

  if (failed) {
    return (
      <Typography variant="body2" color="text.secondary">
        {copy.extractionCoverageFailed}
      </Typography>
    );
  }
  if (!chapters?.length) {
    return null;
  }

  return (
    <div className="extraction-coverage">
      <div className="extraction-coverage-summary">
        <Typography variant="body2" color="text.secondary">
          {coverageSummary(chapters, copy)}
        </Typography>
        <Button size="small" onClick={() => setOpen(true)}>
          {copy.showExtractionCoverage}
        </Button>
      </div>
      <CoverageBar chapters={chapters} />
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        aria-labelledby={titleId}
        fullWidth
        maxWidth="sm"
      >
        <DialogTitle id={titleId}>
          {copy.extractionCoverageTitle}: {book.title}
        </DialogTitle>
        <DialogContent>
          <ol className="coverage-list">
            {chapters.map((chapter) => (
              <li key={chapter.chapter_index}>
                <span>
                  {chapter.chapter_title ?? `${copy.chapter} ${chapter.chapter_index + 1}`}
                </span>
                <Typography
                  component="span"
                  variant="body2"
                  color={isComplete(chapter) ? "primary" : "text.secondary"}
                >
                  {chapterState(chapter, copy)}
                </Typography>
              </li>
            ))}
          </ol>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setOpen(false)}>{copy.close}</Button>
        </DialogActions>
      </Dialog>
    </div>
  );
}
