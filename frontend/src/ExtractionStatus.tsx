import { Button, LinearProgress, Typography } from "@mui/material";
import { Copy, getExtractionErrorMessage } from "./i18n";
import { ErrorNotice } from "./ErrorNotice";
import { StatusNotice } from "./StatusNotice";
import { useExtraction } from "./useExtraction";

function formatTime(timestamp: string, copy: Copy): string {
  return new Date(timestamp).toLocaleString(copy.locale, {
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** The part of the extraction state that stays visible on the book card. */
export function ExtractionStatus({
  copy,
  extraction,
}: {
  copy: Copy;
  extraction: ReturnType<typeof useExtraction>;
}) {
  const { job, interrupted, loading, error, dismissError, dialogOpen, paused, waitingUntil, cancelled, stopRequest } =
    extraction;
  const statusText = interrupted
    ? copy.extractionInterrupted
    : stopRequest === "pause"
      ? copy.extractionPausing
      : stopRequest !== null
        ? copy.extractionCancelling
        : paused
          ? copy.extractionPaused
          : waitingUntil !== null
            ? copy.extractionWaitingForLimit.replace("{time}", formatTime(waitingUntil, copy))
            : cancelled
              ? copy.extractionCancelled
              : job
                ? copy.extractionStatuses[job.status]
                : "";
  // While the dialog is open, it shows the error itself.
  const cardError = dialogOpen ? null : error;
  if (!loading && !cardError && !job) {
    return null;
  }

  return (
    <div className="extraction-controls">
      {loading && (
        <StatusNotice loading>{copy.extractionCheck}</StatusNotice>
      )}
      {cardError && (
        <ErrorNotice copy={copy} message={cardError} onDismiss={dismissError} />
      )}
      {job && (
        <div className="extraction-status" aria-live="polite">
          <Typography variant="body2" color="text.secondary">
            {copy.extractionStatus}: {statusText}
          </Typography>
          {job.status !== "completed" && (
            <div className="extraction-progress">
              <LinearProgress
                variant="determinate"
                value={job.progress}
                aria-label={copy.extractionProgress}
                role="progressbar"
              />
              <Typography variant="body2" component="span">
                {job.progress}%
              </Typography>
            </div>
          )}
          {extraction.skippedBlocks +
            extraction.blocksWithoutFacts +
            extraction.skippedSummaries >
            0 && (
            <div className="extraction-skipped">
              {extraction.skippedBlocks > 0 && (
                <Typography variant="body2" color="text.secondary">
                  {copy.extractionSkippedBlocks.replace(
                    "{count}",
                    String(extraction.skippedBlocks),
                  )}
                </Typography>
              )}
              {extraction.blocksWithoutFacts > 0 && (
                <Typography variant="body2" color="text.secondary">
                  {copy.extractionBlocksWithoutFacts.replace(
                    "{count}",
                    String(extraction.blocksWithoutFacts),
                  )}
                </Typography>
              )}
              {extraction.skippedSummaries > 0 && (
                <Typography variant="body2" color="text.secondary">
                  {copy.extractionSkippedSummaries.replace(
                    "{count}",
                    String(extraction.skippedSummaries),
                  )}
                </Typography>
              )}
              <Button
                size="small"
                disabled={!extraction.canRetrySkipped}
                onClick={() => void extraction.retrySkipped()}
              >
                {copy.retrySkipped}
              </Button>
            </div>
          )}
          {job.status === "error" && !cancelled && (
            <ErrorNotice
              copy={copy}
              message={
                `${copy.extractionFailed} ${getExtractionErrorMessage(job.error_code, copy)} ` +
                `${copy.extractionErrorReference}: ${job.id}`
              }
              onDismiss={() => {}}
            />
          )}
        </div>
      )}
    </div>
  );
}
