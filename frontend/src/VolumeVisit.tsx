import { useEffect, useRef } from "react";
import ArrowBackIcon from "@mui/icons-material/ArrowBack";
import SearchIcon from "@mui/icons-material/Search";
import { Box, Button, IconButton, Paper, Typography } from "@mui/material";

import { Book } from "./api";
import { ChapterNavigation } from "./ChapterNavigation";
import { ChapterSelect } from "./ChapterSelect";
import { ErrorNotice } from "./ErrorNotice";
import { Copy } from "./i18n";
import { LookupPanel } from "./LookupPanel";
import { NotesPanel, ReaderContent } from "./ReaderComponents";
import { LOOKUP_TOGGLE_ID } from "./readerViews";
import { ReadingSettings, readingVariables } from "./readingSettings";
import { ReadingSettingsMenu } from "./ReadingSettingsMenu";
import { SelectionLookupAction } from "./SelectionLookupAction";
import { SourceVisitNotice } from "./SourceVisitNotice";
import { useLookupPanel } from "./useLookupPanel";
import { useReaderNotes } from "./useReaderNotes";
import { findFirstVisiblePosition, scrollToParagraph } from "./useReadingProgress";
import { useTextSelection } from "./useTextSelection";
import { VolumePassage, useVolumePassage } from "./useVolumePassage";
import { JumpToSource, volumeText } from "./volumeLabels";

/**
 * Shows a passage of an earlier volume in place of the book being read. No reading
 * position changes, and lookup asks the visited volume, so that neither the book being
 * read nor any other later volume can appear in it.
 */
export function VolumeVisit({
  passage,
  book,
  readingPosition,
  copy,
  lookup,
  wholeBook,
  readingSettings,
  onReadingSettingsChange,
  onJumpToSource,
  onReturn,
}: {
  passage: VolumePassage;
  /** The book being read, to which the reader returns. */
  book: Book;
  readingPosition: number;
  copy: Copy;
  lookup: ReturnType<typeof useLookupPanel>;
  /** Whether selected text is looked up in the whole volume, as in the book being read. */
  wholeBook: boolean;
  readingSettings: ReadingSettings;
  onReadingSettingsChange: (settings: ReadingSettings) => void;
  /** Opens a passage of a volume before the visited one. */
  onJumpToSource: JumpToSource;
  onReturn: () => void;
}) {
  const textContainer = useRef<HTMLDivElement>(null);
  const { chapters, content, shown, error, retry, showPassage, scrollTo } =
    useVolumePassage(passage, copy);
  const notes = useReaderNotes({
    bookId: passage.bookId,
    // An earlier volume counts as completely read.
    position: chapters[chapters.length - 1]?.end_position ?? null,
    wholeBook,
    copy,
  });
  const { selection, dismissSelection } = useTextSelection(textContainer, content);
  const title =
    volumeText(copy, {
      series_volume: passage.volume,
      book_title: passage.bookTitle,
    }) ??
    passage.bookTitle ??
    "";
  const chapterIndex = chapters.findIndex(({ id }) => id === shown.chapterId);

  useEffect(() => {
    if (content) {
      scrollToParagraph(
        shown.scrollPosition,
        content.paragraphs[0]?.position === shown.scrollPosition,
      );
    }
  }, [content, shown]);

  /** Call with a layout change that reflows the text. */
  function keepPlace() {
    const visiblePosition =
      textContainer.current && findFirstVisiblePosition(textContainer.current);
    if (visiblePosition !== null) {
      scrollTo(visiblePosition);
    }
  }

  function setLookupOpen(open: boolean) {
    if (lookup.layout === "sidebar") {
      keepPlace();
    }
    lookup.setOpen(open);
  }

  function changeReadingSettings(settings: ReadingSettings) {
    if (settings.background === readingSettings.background) {
      keepPlace();
    }
    onReadingSettingsChange(settings);
  }

  function lookUpSelection() {
    if (!selection) {
      return;
    }
    notes.lookUpSelection(selection, null);
    if (!lookup.open) {
      setLookupOpen(true);
    }
    window.getSelection()?.removeAllRanges();
    dismissSelection();
  }

  const jumpToSource: JumpToSource = (chapterId, position, volume) => {
    if (volume.book_id) {
      onJumpToSource(chapterId, position, volume);
      return;
    }
    lookup.closeOverlay();
    showPassage(chapterId, position);
  };

  const captureSelectedText = () =>
    notes.captureSelectedText(textContainer.current, null);

  return (
    <section className="reader volume-visit" aria-labelledby="reader-heading">
      <Box component="header" className="reader-header">
        <div className="reader-header-row">
          <IconButton
            aria-label={copy.returnToVolume.replace("{title}", () => book.title)}
            onClick={onReturn}
          >
            <ArrowBackIcon />
          </IconButton>
          <Typography
            component="h1"
            variant="h6"
            id="reader-heading"
            className="reader-title"
            noWrap
            title={title}
          >
            {title}
          </Typography>
          <ChapterSelect
            copy={copy}
            chapters={chapters}
            selectedChapterId={shown.chapterId}
            onSelect={(chapter) => showPassage(chapter.id, chapter.start_position)}
          />
          <ReadingSettingsMenu
            copy={copy}
            settings={readingSettings}
            onChange={changeReadingSettings}
          />
          <IconButton
            id={LOOKUP_TOGGLE_ID}
            aria-label={copy.openLookup}
            aria-haspopup={lookup.layout === "sidebar" ? undefined : "dialog"}
            aria-expanded={lookup.layout === "sidebar" ? lookup.open : undefined}
            onClick={() =>
              setLookupOpen(!(lookup.layout === "sidebar" && lookup.open))
            }
          >
            <SearchIcon />
          </IconButton>
        </div>
      </Box>
      <div
        className={
          lookup.layout === "sidebar" && lookup.open
            ? "reader-body with-sidebar"
            : "reader-body"
        }
      >
        <div className="reader-view reader-main">
          {error && (
            <ErrorNotice
              copy={copy}
              message={error}
              // The notice hides itself; the failure stays until a retry.
              onDismiss={() => {}}
            >
              <Button size="small" variant="outlined" onClick={retry}>
                {copy.retry}
              </Button>
            </ErrorNotice>
          )}
          <Paper
            component="div"
            variant="outlined"
            className="reader-text"
            data-background={readingSettings.background}
            style={readingVariables(readingSettings)}
            ref={textContainer}
            tabIndex={0}
            aria-label={copy.readerContent}
            onMouseUp={captureSelectedText}
            onKeyUp={captureSelectedText}
          >
            <ReaderContent
              chapterContent={content}
              chapterLoading={content === null && error === null}
              currentPosition={shown.position}
              copy={copy}
            />
          </Paper>
          <div className="reader-bottom">
            {selection && (
              <SelectionLookupAction copy={copy} onLookUp={lookUpSelection} />
            )}
            <SourceVisitNotice
              copy={copy}
              message={copy.volumeVisit
                .replace("{volume}", () => title)
                .replace("{title}", () => book.title)
                .replace("{position}", String(readingPosition + 1))}
              onReturn={onReturn}
            />
          </div>
          <ChapterNavigation
            copy={copy}
            previous={chapters[chapterIndex - 1]}
            next={chapterIndex < 0 ? undefined : chapters[chapterIndex + 1]}
            onSelect={(chapter) => showPassage(chapter.id, chapter.start_position)}
          />
        </div>
        <LookupPanel
          layout={lookup.layout}
          open={lookup.open}
          takeFocus={lookup.openedByUser}
          copy={copy}
          onClose={() => setLookupOpen(false)}
        >
          <NotesPanel
            bookId={passage.bookId}
            copy={copy}
            lookupTerm={notes.lookupTerm}
            lookupEntityOptions={notes.lookupEntityOptions}
            selectedTextPosition={notes.selectedTextPosition}
            lookupResponse={notes.lookupResponse}
            lookupError={notes.lookupError}
            lookupLoading={notes.lookupLoading}
            onLookupSubmit={notes.submitLookup}
            onLookupTermChange={notes.changeLookupTerm}
            onLookupClear={notes.clearLookup}
            onLookupRetry={notes.retryLookup}
            onLookupSuggestionChosen={notes.searchSuggestion}
            onJumpToSource={jumpToSource}
          />
        </LookupPanel>
      </div>
    </section>
  );
}
