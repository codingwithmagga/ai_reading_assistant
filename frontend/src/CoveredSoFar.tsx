import { useEffect, useState } from "react";
import { Typography } from "@mui/material";
import { Summary, getBookRecap } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import { NotesLoadError, SummaryList } from "./noteBlocks";

/** The running overview of a non-fiction book's topics, shown above its chapters. */
export function CoveredSoFar({
  bookId,
  position,
  copy,
}: {
  bookId: string;
  position: number;
  copy: Copy;
}) {
  const [loaded, setLoaded] = useState<{ position: number; summaries: Summary[] } | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let active = true;
    setError(null);
    getBookRecap(bookId, position).then(
      (recap) => {
        if (active) setLoaded({ position, summaries: recap.story_summaries });
      },
      (requestError: unknown) => {
        if (active) setError(getErrorMessage(requestError, copy));
      },
    );
    return () => {
      active = false;
    };
  }, [bookId, position, copy, attempt]);

  if (error) {
    return (
      <NotesLoadError
        copy={copy}
        error={error}
        onRetry={() => setAttempt((current) => current + 1)}
        onDismiss={() => setError(null)}
      />
    );
  }
  // An overview of another position could go beyond the current one.
  if (loaded?.position !== position || loaded.summaries.length === 0) {
    return null;
  }
  return (
    <section className="covered-so-far" aria-labelledby="covered-so-far-heading">
      <Typography id="covered-so-far-heading" component="h2" variant="h6">
        {copy.coveredSoFar}
      </Typography>
      <SummaryList bookId={bookId} copy={copy} summaries={loaded.summaries} />
    </section>
  );
}
