import { MouseEvent, useState } from "react";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import CloseIcon from "@mui/icons-material/Close";
import MoreVertIcon from "@mui/icons-material/MoreVert";
import SearchIcon from "@mui/icons-material/Search";
import {
  Box,
  Button,
  IconButton,
  ListSubheader,
  Menu,
  MenuItem,
  Tab,
  Tabs,
  TextField,
  Typography,
} from "@mui/material";

import { Book, Chapter } from "./api";
import { Copy } from "./i18n";
import {
  LOOKUP_TOGGLE_ID,
  READER_PANEL_ID,
  ReaderViewId,
  readerTabId,
  readerViewsFor,
} from "./readerViews";
import { ReadingSettings } from "./readingSettings";
import { ReadingSettingsMenu } from "./ReadingSettingsMenu";

function ExportMenu({
  copy,
  position,
  loading,
  onExport,
}: {
  copy: Copy;
  position: number | null;
  loading: boolean;
  onExport: (format: "json" | "markdown") => void;
}) {
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  const disabled = position === null || loading;

  function exportAs(format: "json" | "markdown") {
    setAnchor(null);
    onExport(format);
  }

  return (
    <>
      <IconButton
        aria-label={copy.readerMenu}
        aria-haspopup="menu"
        onClick={(event: MouseEvent<HTMLElement>) => setAnchor(event.currentTarget)}
      >
        <MoreVertIcon />
      </IconButton>
      <Menu anchorEl={anchor} open={anchor !== null} onClose={() => setAnchor(null)}>
        <ListSubheader className="export-position">
          {copy.exportPosition}: {position === null ? "—" : position + 1}
        </ListSubheader>
        <MenuItem disabled={disabled} onClick={() => exportAs("json")}>
          {copy.exportJson}
        </MenuItem>
        <MenuItem disabled={disabled} onClick={() => exportAs("markdown")}>
          {copy.exportMarkdown}
        </MenuItem>
      </Menu>
    </>
  );
}

/** Stays visible above all reader views; the tabs move to the bottom on phones. */
export function ReaderHeader({
  book,
  copy,
  chapters,
  selectedChapterId,
  view,
  notesPosition,
  notesPercent,
  manual,
  wholeBook,
  exportLoading,
  readingSettings,
  onReadingSettingsChange,
  onBack,
  onViewChange,
  onChapterChange,
  lookupExpanded,
  onLookup,
  onOpenPosition,
  onFollowReader,
  onExport,
}: {
  book: Book;
  copy: Copy;
  chapters: Chapter[];
  selectedChapterId: string | null;
  view: ReaderViewId;
  notesPosition: number | null;
  notesPercent: number | null;
  manual: boolean;
  /** The notes cover the whole book, whatever the position. */
  wholeBook: boolean;
  exportLoading: boolean;
  readingSettings: ReadingSettings;
  onReadingSettingsChange: (settings: ReadingSettings) => void;
  onBack: () => void;
  onViewChange: (view: ReaderViewId) => void;
  onChapterChange: (chapter: Chapter) => void;
  /** Whether the lookup sidebar is shown; null if lookup opens as a dialog. */
  lookupExpanded: boolean | null;
  onLookup: () => void;
  onOpenPosition: () => void;
  onFollowReader: () => void;
  onExport: (format: "json" | "markdown") => void;
}) {
  const chipText = wholeBook
    ? copy.wholeBookChip
    : (manual ? copy.manualChip : copy.positionChip).replace(
        "{percent}",
        notesPercent === null ? "—" : String(notesPercent),
      );
  const beyondReader = manual || wholeBook;

  return (
    <Box component="header" className="reader-header">
      <div className="reader-header-row">
        <IconButton aria-label={copy.backToLibrary} onClick={onBack}>
          <ArrowBackIcon />
        </IconButton>
        <Typography
          component="h1"
          variant="h6"
          id="reader-heading"
          className="reader-title"
          noWrap
          title={book.title}
        >
          {book.title}
        </Typography>
        <TextField
          select
          size="small"
          className="reader-chapter"
          label={copy.selectChapter}
          value={selectedChapterId ?? ""}
          onChange={(event) => {
            const chapter = chapters.find((item) => item.id === event.target.value);
            if (chapter) {
              onChapterChange(chapter);
            }
          }}
          SelectProps={{ native: true }}
        >
          {chapters.map((chapter) => (
            <option key={chapter.id} value={chapter.id}>
              {chapter.title || `${copy.chapter} ${chapter.index + 1}`}
            </option>
          ))}
        </TextField>
        <ReadingSettingsMenu
          copy={copy}
          settings={readingSettings}
          onChange={onReadingSettingsChange}
        />
        <IconButton
          id={LOOKUP_TOGGLE_ID}
          aria-label={copy.openLookup}
          aria-haspopup={lookupExpanded === null ? "dialog" : undefined}
          aria-expanded={lookupExpanded ?? undefined}
          onClick={onLookup}
        >
          <SearchIcon />
        </IconButton>
        <ExportMenu
          copy={copy}
          position={notesPosition}
          loading={exportLoading}
          onExport={onExport}
        />
      </div>
      <div className="reader-header-row reader-header-views">
        <Tabs
          className="reader-tabs"
          variant="fullWidth"
          aria-label={copy.readerViews}
          value={view}
          onChange={(_, next: ReaderViewId) => onViewChange(next)}
        >
          {readerViewsFor(book).map(({ id, label }) => (
            <Tab
              key={id}
              id={readerTabId(id)}
              value={id}
              label={copy[label]}
              aria-controls={READER_PANEL_ID}
            />
          ))}
        </Tabs>
        <div className="reader-position">
          {/* Notes beyond the reading position stand out. */}
          <Button
            size="small"
            variant={beyondReader ? "contained" : "outlined"}
            color={beyondReader ? "warning" : "primary"}
            aria-haspopup="dialog"
            onClick={onOpenPosition}
          >
            {chipText}
          </Button>
          {beyondReader && (
            <IconButton aria-label={copy.followReader} onClick={onFollowReader}>
              <CloseIcon />
            </IconButton>
          )}
        </div>
      </div>
    </Box>
  );
}
