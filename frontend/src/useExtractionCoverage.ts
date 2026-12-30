import { useEffect, useState } from "react";
import { ExtractionCoverageChapter, ExtractionJob, getExtractionCoverage } from "./api";

/** Changes whenever the job stores, repeats, or loses text blocks. */
function coverageRevision(job: ExtractionJob | null): string {
  return job === null
    ? "no job"
    : [
        job.id,
        job.status,
        job.last_completed_chapter_index,
        job.last_completed_block_index,
        job.skipped_blocks,
      ].join("/");
}

/** Loads which chapters are extracted, and again whenever the polled job moves on. */
export function useExtractionCoverage(
  bookId: string,
  job: ExtractionJob | null,
  enabled: boolean,
) {
  const [chapters, setChapters] = useState<ExtractionCoverageChapter[] | null>(null);
  const [failed, setFailed] = useState(false);
  const revision = coverageRevision(job);

  useEffect(() => {
    if (!enabled) {
      return;
    }
    let active = true;
    getExtractionCoverage(bookId).then(
      (coverage) => {
        if (active) {
          setChapters(coverage);
          setFailed(false);
        }
      },
      () => {
        if (active) {
          setFailed(true);
        }
      },
    );
    return () => {
      active = false;
    };
  }, [bookId, enabled, revision]);

  return { chapters, failed };
}
