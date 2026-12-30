import { useId, useState } from "react";
import MoreVertIcon from "@mui/icons-material/MoreVert";
import { Button, Card, Chip, IconButton, Menu, MenuItem, Typography } from "@mui/material";
import { Book } from "./api";
import { Copy, getStatusLabel } from "./i18n";
import { BookKindDialog } from "./BookKindDialog";
import { CancelExtractionDialog } from "./CancelExtractionDialog";
import { ErrorNotice } from "./ErrorNotice";
import { ExtractionCoverage } from "./ExtractionCoverage";
import { ExtractionDialog } from "./ExtractionDialog";
import { ReExtractDialog } from "./ReExtractDialog";
import { ExtractionStatus } from "./ExtractionStatus";
import { RewriteSummariesDialog } from "./RewriteSummariesDialog";
import { SeriesDialog } from "./SeriesDialog";
import { StatusNotice } from "./StatusNotice";
import { useBookKind } from "./useBookKind";
import { useBookSeries } from "./useBookSeries";
import { useExtraction } from "./useExtraction";
import { loadNotesPosition, useNotesExport } from "./useNotesExport";

export function BookCard({
  book,
  copy,
  onOpen,
  onDelete,
  onSeriesChanged,
  onKindChanged,
  onJobPhaseChanged,
  openDisabled,
  deleteDisabled,
  deleting,
}: {
  book: Book;
  copy: Copy;
  onOpen: () => void;
  onDelete: () => void;
  onSeriesChanged: () => void;
  onKindChanged: () => void;
  onJobPhaseChanged: () => void;
  openDisabled: boolean;
  deleteDisabled: boolean;
  deleting: boolean;
}) {
  const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null);
  const menuId = useId();
  const extraction = useExtraction(book, copy, onJobPhaseChanged);
  const series = useBookSeries(book, copy, onSeriesChanged);
  const bookKind = useBookKind(book, copy, extraction, onKindChanged);
  const notesExport = useNotesExport({
    book,
    getPosition: () => loadNotesPosition(book),
    copy,
  });
  const kindLabel =
    book.subject === null
      ? copy.bookKindNovel
      : `${copy.bookKindNonfiction} · ${copy.bookSubjects[book.subject]}`;

  return (
    <Card component="li" variant="outlined" className="book-card">
      <div className="book-card-copy">
        <Typography component="h3" variant="h6">
          {book.title}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {book.author && `${book.author} · `}
          {getStatusLabel(book.status, copy)}
          {book.series_name !== null && book.series_volume !== null &&
            " · " +
              copy.seriesBadge
                .replace("{name}", book.series_name)
                .replace("{volume}", String(book.series_volume))}
        </Typography>
        <Chip size="small" variant="outlined" label={kindLabel} />
      </div>
      <div className="book-card-actions">
        <Button variant="contained" onClick={onOpen} disabled={openDisabled}>
          {copy.openBook}
        </Button>
        <IconButton
          aria-label={copy.bookActions.replace("{title}", book.title)}
          aria-haspopup="menu"
          aria-controls={menuAnchor ? menuId : undefined}
          aria-expanded={Boolean(menuAnchor)}
          onClick={(event) => setMenuAnchor(event.currentTarget)}
        >
          <MoreVertIcon />
        </IconButton>
        <Menu
          id={menuId}
          anchorEl={menuAnchor}
          open={Boolean(menuAnchor)}
          onClose={() => setMenuAnchor(null)}
        >
          {extraction.supported && (
            <MenuItem
              disabled={!extraction.canStart}
              onClick={() => {
                setMenuAnchor(null);
                extraction.openDialog();
              }}
            >
              {copy.extractNotes}
            </MenuItem>
          )}
          {extraction.supported && (
            <MenuItem
              disabled={!extraction.canReExtract}
              onClick={() => {
                setMenuAnchor(null);
                extraction.openReExtractDialog();
              }}
            >
              {copy.reExtractNotes}
            </MenuItem>
          )}
          {extraction.supported && (
            <MenuItem
              disabled={!extraction.canRewriteSummaries}
              onClick={() => {
                setMenuAnchor(null);
                extraction.openRewriteDialog();
              }}
            >
              {copy.rewriteSummaries}
            </MenuItem>
          )}
          {extraction.supported && (
            <MenuItem
              disabled={!extraction.canPause && !extraction.canResume}
              onClick={() => {
                setMenuAnchor(null);
                void (extraction.canResume ? extraction.resume() : extraction.pause());
              }}
            >
              {extraction.canResume ? copy.resumeExtraction : copy.pauseExtraction}
            </MenuItem>
          )}
          {extraction.supported && (
            <MenuItem
              disabled={!extraction.canCancel}
              onClick={() => {
                setMenuAnchor(null);
                extraction.openCancelDialog();
              }}
            >
              {copy.cancelExtraction}
            </MenuItem>
          )}
          <MenuItem
            disabled={openDisabled || notesExport.exportLoading}
            onClick={() => {
              setMenuAnchor(null);
              void notesExport.exportNotes("markdown");
            }}
          >
            {copy.exportNotesMarkdown}
          </MenuItem>
          <MenuItem
            onClick={() => {
              setMenuAnchor(null);
              series.openDialog();
            }}
          >
            {copy.assignSeries}
          </MenuItem>
          <MenuItem
            disabled={extraction.loading || extraction.starting || extraction.jobBlocksKindChange}
            onClick={() => {
              setMenuAnchor(null);
              bookKind.openDialog();
            }}
          >
            {copy.changeBookKind}
          </MenuItem>
          <MenuItem
            disabled={deleteDisabled}
            sx={{ color: "error.main" }}
            onClick={() => {
              setMenuAnchor(null);
              onDelete();
            }}
          >
            {copy.deleteBook}
          </MenuItem>
        </Menu>
      </div>
      {deleting && <StatusNotice loading>{copy.deletingBook}</StatusNotice>}
      {notesExport.exportLoading && (
        <StatusNotice loading>{copy.exportingNotes}</StatusNotice>
      )}
      {notesExport.exportedPosition !== null && (
        <StatusNotice>
          {book.whole_book_lookup
            ? copy.exportedWholeBook
            : copy.exportedToPosition.replace(
                "{position}",
                String(notesExport.exportedPosition + 1),
              )}
        </StatusNotice>
      )}
      {notesExport.exportError && (
        <ErrorNotice
          copy={copy}
          message={`${copy.exportFailed} ${notesExport.exportError}`}
          onDismiss={notesExport.dismissExportError}
        />
      )}
      <ExtractionStatus copy={copy} extraction={extraction} />
      <ExtractionCoverage book={book} copy={copy} extraction={extraction} />
      <ExtractionDialog book={book} copy={copy} extraction={extraction} />
      <ReExtractDialog book={book} copy={copy} extraction={extraction} />
      <RewriteSummariesDialog copy={copy} extraction={extraction} />
      <CancelExtractionDialog copy={copy} extraction={extraction} />
      <SeriesDialog book={book} copy={copy} series={series} />
      <BookKindDialog book={book} copy={copy} bookKind={bookKind} />
    </Card>
  );
}
