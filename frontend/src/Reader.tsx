import { useMemo, useRef, useState } from "react";
import { Button, Paper, Typography } from "@mui/material";
import { Book, Chapter } from "./api";
import { ChapterNavigation } from "./ChapterNavigation";
import { ChapterOverview } from "./ChapterOverview";
import { CoveredSoFar } from "./CoveredSoFar";
import { DiscoveredPersons } from "./DiscoveredPersons";
import { useExpandedSections } from "./useExpandedSections";
import { LookupPanel } from "./LookupPanel";
import {
  NotesPanel,
  ReaderContent,
} from "./ReaderComponents";
import { Copy, copyForBookKind } from "./i18n";
import { PositionDialog } from "./PositionDialog";
import { ReaderHeader } from "./ReaderHeader";
import { READER_PANEL_ID, ReaderViewId, readerTabId } from "./readerViews";
import { useEntityLinks } from "./useEntityLinks";
import { useReaderNotes } from "./useReaderNotes";
import { ErrorNotice } from "./ErrorNotice";
import { EventsView } from "./EventsView";
import { GlossaryView } from "./GlossaryView";
import { StatusNotice } from "./StatusNotice";
import { useManualPosition } from "./useManualPosition";
import { useNotesExport } from "./useNotesExport";
import { useWholeBookLookup } from "./useWholeBookLookup";
import { useReaderPosition } from "./useReaderPosition";
import {
  findFirstVisiblePosition,
  useReadingProgress,
} from "./useReadingProgress";
import { SelectionLookupAction } from "./SelectionLookupAction";
import { useLookupPanel } from "./useLookupPanel";
import { useTextSelection } from "./useTextSelection";
import { ReadingSettings, readingVariables } from "./readingSettings";
import { useReadingSettings } from "./useReadingSettings";
import { SourceVisitNotice } from "./SourceVisitNotice";
import { VolumePassage } from "./useVolumePassage";
import { JumpToSource } from "./volumeLabels";
import { VolumeVisit } from "./VolumeVisit";

export interface ReaderProps {
  book: Book;
  copy: Copy;
  onBack: () => void;
  /** Called with the stored book after a setting of it changed. */
  onBookChange: (book: Book) => void;
}

const PERSON_TYPES = { fiction: ["person"], nonfiction: ["person", "group"] } as const;

function toPercent(position: number, first: number, last: number): number {
  return last > first
    ? Math.round(((position - first) / (last - first)) * 100)
    : 100;
}

export function Reader({ book, copy: baseCopy, onBack, onBookChange }: ReaderProps) {
  const copy = useMemo(
    () => copyForBookKind(baseCopy, book.kind),
    [baseCopy, book.kind],
  );
  const wholeBook = useWholeBookLookup(book, copy, onBookChange);
  const [readerView, setReaderView] = useState<ReaderViewId>("reader");
  const [positionOpen, setPositionOpen] = useState(false);
  // A passage of an earlier volume, shown instead of this book until the reader returns.
  const [volumeVisit, setVolumeVisit] = useState<VolumePassage | null>(null);
  const lookup = useLookupPanel();
  const sections = useExpandedSections();
  const textContainer = useRef<HTMLDivElement>(null);
  const [readingSettings, setReadingSettings] = useReadingSettings();
  const manual = useManualPosition(copy);
  const position = useReaderPosition({
    bookId: book.id,
    copy,
    onChapterShown: manual.setManualChapterId,
  });
  const {
    chapters,
    selectedChapterId,
    chapterContent,
    currentPosition,
    readerLoading,
    chapterLoading,
    readerError,
    sourcePosition,
  } = position;
  const {
    manualPosition,
    manualChapterId,
    percentage,
    positionMethod,
    manualPositionError,
  } = manual;
  const lastPosition = chapters[chapters.length - 1]?.end_position ?? null;
  const activeNotesPosition = wholeBook.enabled
    ? lastPosition
    : (manualPosition ?? currentPosition);
  const notes = useReaderNotes({
    bookId: book.id,
    position: activeNotesPosition,
    wholeBook: wholeBook.enabled,
    copy,
  });
  const entityLinks = useEntityLinks({
    bookId: book.id,
    position: activeNotesPosition,
    inSeries: book.series_id != null,
    copy,
    onChanged: () => {
      notes.retryChapterOverview();
      if (notes.lookupResponse) {
        notes.retryLookup();
      }
    },
  });
  const progress = useReadingProgress({
    bookId: book.id,
    copy,
    position,
    textContainer,
    textShown: readerView === "reader" && volumeVisit === null,
  });
  const { selection, dismissSelection } = useTextSelection(
    textContainer,
    // Another view or chapter replaces the selected text.
    readerView === "reader" && volumeVisit === null ? chapterContent : null,
  );
  const { exportLoading, exportError, exportNotes, dismissExportError } =
    useNotesExport({ book, getPosition: () => activeNotesPosition, copy });

  function changeView(view: ReaderViewId) {
    setReaderView(view);
    if (view === "reader") {
      // The other views unmount the text, so scroll offset and tracking are lost.
      position.restoreShownPosition();
    } else {
      window.scrollTo({ top: 0, behavior: "instant" });
    }
  }

  const showSource: JumpToSource = (chapterId, passagePosition, volume) => {
    lookup.closeOverlay();
    setReaderView("reader");
    // Only notes of an earlier volume name their book.
    if (volume.book_id) {
      setVolumeVisit({
        bookId: volume.book_id,
        bookTitle: volume.book_title ?? null,
        volume: volume.series_volume ?? null,
        chapterId,
        position: passagePosition,
      });
      return;
    }
    position.showSource(chapterId, passagePosition);
  };

  function returnFromVolume() {
    setVolumeVisit(null);
    position.returnToReadingPosition();
  }

  /** Selecting a chapter moves the reading position to its start. */
  function showChapter(chapter: Chapter) {
    position.showPosition(chapter.id, chapter.start_position);
  }

  function changeReadingSettings(settings: ReadingSettings) {
    setReadingSettings(settings);
    const reflows = settings.background === readingSettings.background;
    if (reflows && readerView === "reader") {
      // The reflow would leave another paragraph below the header.
      position.restoreShownPosition();
    }
  }

  function setLookupOpen(open: boolean) {
    if (lookup.layout === "sidebar") {
      // The sidebar narrows or widens the text.
      progress.keepPlace();
    }
    lookup.setOpen(open);
  }

  // A source visit shows other text, which must not reveal later notes.
  const selectionLimit = sourcePosition === null ? null : activeNotesPosition;

  function captureSelectedText() {
    notes.captureSelectedText(textContainer.current, selectionLimit);
  }

  function followReader() {
    wholeBook.setEnabled(false);
    manual.followReader();
  }

  function lookUpSelection() {
    if (!selection) {
      return;
    }
    notes.lookUpSelection(selection, selectionLimit);
    if (!lookup.open) {
      setLookupOpen(true);
    }
    window.getSelection()?.removeAllRanges();
    dismissSelection();
  }

  function resumeReadingHere() {
    const container = textContainer.current;
    const visiblePosition =
      (container && findFirstVisiblePosition(container)) ?? sourcePosition;
    if (selectedChapterId && visiblePosition !== null) {
      position.showPosition(selectedChapterId, visiblePosition);
    }
  }

  if (readerLoading) {
    return <StatusNotice loading>{copy.loadingReader}</StatusNotice>;
  }
  if (readerError) {
    return (
      <section className="reader">
        <Button variant="outlined" onClick={onBack}>
          {copy.backToLibrary}
        </Button>
        <ErrorNotice
          copy={copy}
          message={readerError}
          onDismiss={position.dismissReaderError}
        />
        <Button variant="contained" onClick={position.retryReaderLoad}>
          {copy.retry}
        </Button>
      </section>
    );
  }
  if (chapters.length === 0) {
    return (
      <section className="reader">
        <Button variant="outlined" onClick={onBack}>
          {copy.backToLibrary}
        </Button>
        <Typography className="empty-state" sx={{ mt: 2 }}>
          {copy.noChapters}
        </Typography>
      </section>
    );
  }

  if (volumeVisit && currentPosition !== null) {
    return (
      <VolumeVisit
        key={volumeVisit.bookId}
        passage={volumeVisit}
        book={book}
        readingPosition={currentPosition}
        copy={copy}
        lookup={lookup}
        wholeBook={wholeBook.enabled}
        readingSettings={readingSettings}
        onReadingSettingsChange={setReadingSettings}
        onJumpToSource={showSource}
        onReturn={returnFromVolume}
      />
    );
  }

  const firstPosition = chapters[0].start_position;
  const totalPositions = chapters[chapters.length - 1].end_position;
  const chapterIndex = chapters.findIndex(
    (chapter) => chapter.id === selectedChapterId,
  );
  const notesPercent =
    activeNotesPosition === null
      ? null
      : toPercent(activeNotesPosition, firstPosition, totalPositions);

  return (
    <section className="reader" aria-labelledby="reader-heading">
      <ReaderHeader
        book={book}
        copy={copy}
        chapters={chapters}
        selectedChapterId={selectedChapterId}
        view={readerView}
        notesPosition={activeNotesPosition}
        notesPercent={notesPercent}
        manual={manualPosition !== null}
        wholeBook={wholeBook.enabled}
        exportLoading={exportLoading}
        readingSettings={readingSettings}
        onReadingSettingsChange={changeReadingSettings}
        onBack={onBack}
        onViewChange={changeView}
        onChapterChange={showChapter}
        lookupExpanded={lookup.layout === "sidebar" ? lookup.open : null}
        onLookup={() =>
          // Only the sidebar leaves the magnifier reachable while open.
          setLookupOpen(!(lookup.layout === "sidebar" && lookup.open))
        }
        onOpenPosition={() => setPositionOpen(true)}
        onFollowReader={followReader}
        onExport={(format) => void exportNotes(format)}
      />
      {exportLoading && (
        <StatusNotice loading>{copy.exportingNotes}</StatusNotice>
      )}
      {exportError && (
        <ErrorNotice
          copy={copy}
          message={`${copy.exportFailed} ${exportError}`}
          onDismiss={dismissExportError}
        />
      )}
      {/* The open lookup panel shows this error next to its switch. */}
      {wholeBook.error && !lookup.open && (
        <ErrorNotice
          copy={copy}
          message={wholeBook.error}
          onDismiss={wholeBook.dismissError}
        />
      )}
      <PositionDialog
        open={positionOpen}
        onClose={() => setPositionOpen(false)}
        currentPosition={currentPosition}
        activeNotesPosition={activeNotesPosition}
        chapters={chapters}
        copy={copy}
        manualChapterId={manualChapterId}
        manualPosition={manualPosition}
        wholeBook={wholeBook.enabled}
        manualPositionError={manualPositionError}
        onApplyManualPosition={(event) => {
          if (manual.applyManualPosition(event, chapters)) {
            // The last choice wins over the whole-book lookup.
            wholeBook.setEnabled(false);
            setPositionOpen(false);
          }
        }}
        onFollowReader={() => {
          followReader();
          setPositionOpen(false);
        }}
        onManualChapterChange={manual.changeManualChapter}
        onManualPositionMethodChange={manual.changePositionMethod}
        onManualPositionErrorDismiss={manual.dismissManualPositionError}
        onPercentageChange={manual.changePercentage}
        percentage={percentage}
        positionMethod={positionMethod}
        totalPositions={totalPositions}
      />

      <div
        className={
          lookup.layout === "sidebar" && lookup.open
            ? "reader-body with-sidebar"
            : "reader-body"
        }
      >
      <div
        className="reader-view"
        role="tabpanel"
        id={READER_PANEL_ID}
        aria-labelledby={readerTabId(readerView)}
      >
      {readerView === "events" ? (
        <EventsView
          bookId={book.id}
          position={activeNotesPosition}
          copy={copy}
          sections={sections}
          onJumpToSource={showSource}
        />
      ) : readerView === "glossary" ? (
        <GlossaryView
          bookId={book.id}
          copy={copy}
          entities={notes.lookupEntityOptions}
          overview={notes.chapterOverview}
          loading={notes.chapterOverviewLoading}
          error={notes.lookupEntityError ?? notes.chapterOverviewError}
          sections={sections}
          entityLinks={entityLinks}
          onRetry={notes.retryChapterOverview}
          onErrorDismiss={notes.clearChapterOverviewError}
          onJumpToSource={showSource}
        />
      ) : readerView === "persons" ? (
        <DiscoveredPersons
          bookId={book.id}
          types={PERSON_TYPES[book.kind]}
          copy={copy}
          entities={notes.lookupEntityOptions}
          overview={notes.chapterOverview}
          loading={notes.chapterOverviewLoading}
          error={notes.lookupEntityError ?? notes.chapterOverviewError}
          sections={sections}
          entityLinks={entityLinks}
          onRetry={notes.retryChapterOverview}
          onErrorDismiss={notes.clearChapterOverviewError}
          onJumpToSource={showSource}
        />
      ) : readerView === "overview" ? (
        <ChapterOverview
          copy={copy}
          overview={notes.chapterOverview}
          loading={notes.chapterOverviewLoading}
          error={notes.chapterOverviewError}
          sections={sections}
          intro={
            book.kind === "nonfiction" &&
            activeNotesPosition !== null && (
              <CoveredSoFar
                bookId={book.id}
                position={activeNotesPosition}
                copy={copy}
              />
            )
          }
          onRetry={notes.retryChapterOverview}
          onErrorDismiss={notes.clearChapterOverviewError}
          onJumpToSource={showSource}
        />
      ) : (
      <div className="reader-main">
        {progress.progressError && (
          <ErrorNotice
            copy={copy}
            message={`${copy.saveFailed} ${progress.progressError}`}
            onDismiss={progress.dismissProgressError}
          >
            <Button
              size="small"
              variant="outlined"
              onClick={progress.retryProgressSave}
            >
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
            chapterContent={chapterContent}
            chapterLoading={chapterLoading}
            currentPosition={sourcePosition ?? currentPosition}
            copy={copy}
          />
        </Paper>
        {/* Below the text, so that appearing does not move it. */}
        {!progress.progressError && progress.savingSlowly && (
          <StatusNotice loading>{copy.savePending}</StatusNotice>
        )}
        {/* Stays at the lower screen edge, wherever the page is scrolled. */}
        <div className="reader-bottom">
          {selection && (
            <SelectionLookupAction copy={copy} onLookUp={lookUpSelection} />
          )}
          {sourcePosition !== null && currentPosition !== null && (
            <SourceVisitNotice
              copy={copy}
              message={copy.sourceVisit.replace(
                "{position}",
                String(currentPosition + 1),
              )}
              onReturn={position.returnToReadingPosition}
              onResumeHere={resumeReadingHere}
            />
          )}
        </div>
        <ChapterNavigation
          copy={copy}
          previous={chapters[chapterIndex - 1]}
          next={chapters[chapterIndex + 1]}
          onSelect={showChapter}
        />
      </div>
      )}
      </div>
      <LookupPanel
        layout={lookup.layout}
        open={lookup.open}
        takeFocus={lookup.openedByUser}
        copy={copy}
        onClose={() => setLookupOpen(false)}
      >
        <NotesPanel
          bookId={book.id}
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
          onJumpToSource={showSource}
          wholeBook={wholeBook}
          entityLinks={
            // Corrections use the notes position; a lookup of selected text may be earlier.
            notes.lookupResponse?.position === activeNotesPosition
              ? entityLinks
              : undefined
          }
        />
      </LookupPanel>
      </div>
    </section>
  );
}
