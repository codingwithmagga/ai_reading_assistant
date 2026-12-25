import { FormEventHandler } from "react";
import {
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Stack,
  TextField,
  Typography,
} from "@mui/material";

import { Chapter } from "./api";
import { Copy } from "./i18n";
import { ErrorNotice } from "./ErrorNotice";

export function PositionDialog({
  open,
  onClose,
  currentPosition,
  activeNotesPosition,
  chapters,
  copy,
  manualChapterId,
  manualPosition,
  wholeBook,
  manualPositionError,
  onApplyManualPosition,
  onFollowReader,
  onManualChapterChange,
  onManualPositionMethodChange,
  onManualPositionErrorDismiss,
  onPercentageChange,
  percentage,
  positionMethod,
  totalPositions,
}: {
  open: boolean;
  onClose: () => void;
  currentPosition: number | null;
  activeNotesPosition: number | null;
  chapters: Chapter[];
  copy: Copy;
  manualChapterId: string;
  manualPosition: number | null;
  wholeBook: boolean;
  manualPositionError: string | null;
  onApplyManualPosition: FormEventHandler<HTMLFormElement>;
  onFollowReader: () => void;
  onManualChapterChange: (chapterId: string) => void;
  onManualPositionMethodChange: (value: "chapter" | "percentage") => void;
  onManualPositionErrorDismiss: () => void;
  onPercentageChange: (value: string) => void;
  percentage: string;
  positionMethod: "chapter" | "percentage";
  totalPositions: number;
}) {
  const display = (position: number | null) =>
    `${position === null ? "—" : position + 1} ${copy.positionOf} ${totalPositions + 1}`;

  return (
    <Dialog
      open={open}
      onClose={onClose}
      fullWidth
      maxWidth="xs"
      aria-labelledby="notes-position-heading"
    >
      <DialogTitle id="notes-position-heading">{copy.notesPosition}</DialogTitle>
      <DialogContent className="notes-position">
        <div className="notes-position-status">
          <Typography>
            {copy.readingPosition}: {display(currentPosition)}
          </Typography>
          <Typography role="status" color="text.secondary">
            {wholeBook
              ? copy.wholeBookActive
              : manualPosition === null
                ? copy.readerPositionActive
                : copy.manualPositionActive}
          </Typography>
          {(wholeBook || manualPosition !== null) && (
            <>
              <Typography>
                {copy.notesPosition}: {display(activeNotesPosition)}
              </Typography>
              <Button size="small" variant="outlined" onClick={onFollowReader}>
                {copy.followReader}
              </Button>
            </>
          )}
        </div>
        <form
          className="manual-position-form"
          noValidate
          onSubmit={onApplyManualPosition}
        >
          <Typography component="h4" variant="subtitle1">
            {copy.manualPosition}
          </Typography>
          <Stack spacing={1.5} className="manual-position-fields">
            <TextField
              select
              fullWidth
              size="small"
              label={copy.positionMethod}
              value={positionMethod}
              onChange={(event) => {
                if (
                  event.target.value === "chapter" ||
                  event.target.value === "percentage"
                ) {
                  onManualPositionMethodChange(event.target.value);
                }
              }}
              SelectProps={{ native: true }}
              // Keeps the floating label inside the scrolling dialog content.
              sx={{ mt: 0.5 }}
            >
              <option value="chapter">{copy.byChapter}</option>
              <option value="percentage">{copy.byPercentage}</option>
            </TextField>
            {positionMethod === "chapter" ? (
              <TextField
                select
                fullWidth
                size="small"
                label={copy.positionChapter}
                value={manualChapterId}
                onChange={(event) => onManualChapterChange(event.target.value)}
                SelectProps={{ native: true }}
              >
                {chapters.map((chapter) => (
                  <option key={chapter.id} value={chapter.id}>
                    {chapter.title || `${copy.chapter} ${chapter.index + 1}`}
                  </option>
                ))}
              </TextField>
            ) : (
              <TextField
                size="small"
                label={copy.percentage}
                type="number"
                inputProps={{ min: 0, max: 100, step: "any" }}
                value={percentage}
                onChange={(event) => onPercentageChange(event.target.value)}
              />
            )}
          </Stack>
          {manualPositionError && (
            <ErrorNotice
              copy={copy}
              message={manualPositionError}
              onDismiss={onManualPositionErrorDismiss}
            />
          )}
          <Button type="submit" variant="contained">
            {copy.applyPosition}
          </Button>
        </form>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{copy.close}</Button>
      </DialogActions>
    </Dialog>
  );
}
