import { useRef, useState } from "react";
import {
  Box,
  Button,
  Paper,
  Stack,
  TextField,
  Typography,
} from "@mui/material";
import { Book } from "./api";
import {
  ChapterOverview,
  DiscoveredPersons,
  NotesExportPanel,
  NotesPanel,
  PositionControls,
  ReaderContent,
} from "./ReaderComponents";
import { Copy } from "./i18n";
import { useReaderNotes } from "./useReaderNotes";
import { ErrorNotice } from "./ErrorNotice";
import { EventsView } from "./EventsView";
import { StatusNotice } from "./StatusNotice";
import { useManualPosition } from "./useManualPosition";
import { useNotesExport } from "./useNotesExport";
import { useReaderPosition } from "./useReaderPosition";
import {
  findFirstVisiblePosition,
  useReadingProgress,
} from "./useReadingProgress";
import { SourceVisitNotice } from "./SourceVisitNotice";

export interface ReaderProps {
  book: Book;
  copy: Copy;
  onBack: () => void;
}

export function Reader({ book, copy, onBack }: ReaderProps) {
  const [readerView, setReaderView] = useState<
    "reader" | "overview" | "persons" | "events"
  >("reader");
  const scrollContainer = useRef<HTMLDivElement>(null);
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
  const activeNotesPosition = manualPosition ?? currentPosition;
  const notes = useReaderNotes({
    bookId: book.id,
    position: activeNotesPosition,
    copy,
  });
  const progress = useReadingProgress({
    bookId: book.id,
    copy,
    position,
    scrollContainer,
  });
  const { exportLoading, exportError, exportNotes, dismissExportError } =
    useNotesExport({ bookId: book.id, position: activeNotesPosition, copy });

  function openReaderView() {
    if (readerView === "reader") {
      return;
    }
    setReaderView("reader");
    // The other views unmount the text, so scroll offset and tracking are lost.
    position.restoreShownPosition();
  }

  function showSource(chapterId: string, passagePosition: number) {
    setReaderView("reader");
    position.showSource(chapterId, passagePosition);
  }

  function resumeReadingHere() {
    const container = scrollContainer.current;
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

  const activeChapter = chapters.find((chapter) => chapter.id === selectedChapterId);
  const totalPositions = chapters[chapters.length - 1]?.end_position ?? 0;

  return (
    <section className="reader" aria-labelledby="reader-heading">
      <Stack
        direction={{ xs: "column", sm: "row" }}
        justifyContent="space-between"
        alignItems={{ xs: "stretch", sm: "center" }}
        spacing={1.5}
        className="reader-toolbar"
      >
        <Button variant="outlined" onClick={onBack}>
          {copy.backToLibrary}
        </Button>
        <Stack direction="row" spacing={1}>
          <Button
            variant={readerView === "reader" ? "contained" : "outlined"}
            onClick={openReaderView}
          >
            {copy.readerView}
          </Button>
          <Button
            variant={readerView === "overview" ? "contained" : "outlined"}
            onClick={() => setReaderView("overview")}
          >
            {copy.chapterOverview}
          </Button>
          <Button
            variant={readerView === "persons" ? "contained" : "outlined"}
            onClick={() => setReaderView("persons")}
          >
            {copy.discoveredPersons}
          </Button>
          <Button
            variant={readerView === "events" ? "contained" : "outlined"}
            onClick={() => setReaderView("events")}
          >
            {"Was ist passiert?"}
          </Button>
        </Stack>
        <TextField
          select
          size="small"
          label={copy.selectChapter}
          value={selectedChapterId ?? ""}
          onChange={(event) => {
            const nextChapter = chapters.find(
              (chapter) => chapter.id === event.target.value,
            );
            if (nextChapter) {
              position.showPosition(nextChapter.id, nextChapter.start_position);
            }
          }}
          SelectProps={{ native: true }}
          sx={{ minWidth: { sm: 260 } }}
        >
          {chapters.map((chapter) => (
            <option key={chapter.id} value={chapter.id}>
              {chapter.title || `${copy.chapter} ${chapter.index + 1}`}
            </option>
          ))}
        </TextField>
      </Stack>
      <Box className="reader-heading">
        <Typography component="h2" variant="h5" id="reader-heading">
          {book.title}
        </Typography>
        <Typography color="text.secondary">
          {copy.readingPosition}: {currentPosition === null ? "—" : currentPosition + 1}{" "}
          {copy.positionOf} {totalPositions + 1}
        </Typography>
      </Box>

      <PositionControls
        activeNotesPosition={activeNotesPosition}
        chapters={chapters}
        copy={copy}
        manualChapterId={manualChapterId}
        manualPosition={manualPosition}
        manualPositionError={manualPositionError}
        onApplyManualPosition={(event) =>
          manual.applyManualPosition(event, chapters)
        }
        onFollowReader={manual.followReader}
        onManualChapterChange={manual.changeManualChapter}
        onManualPositionMethodChange={manual.changePositionMethod}
        onManualPositionErrorDismiss={manual.dismissManualPositionError}
        onPercentageChange={manual.changePercentage}
        percentage={percentage}
        positionMethod={positionMethod}
        totalPositions={totalPositions}
      />

      {readerView === "events" ? (
        <Box sx={{ p: 2 }}>
          <EventsView
            bookId={book.id}
            position={activeNotesPosition}
            copy={copy}
          />
        </Box>
      ) : readerView === "persons" ? (
        <DiscoveredPersons
          copy={copy}
          persons={notes.lookupEntityOptions}
          overview={notes.chapterOverview}
          loading={notes.chapterOverviewLoading}
          error={notes.lookupEntityError ?? notes.chapterOverviewError}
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
          onRetry={notes.retryChapterOverview}
          onErrorDismiss={notes.clearChapterOverviewError}
          onJumpToSource={showSource}
        />
      ) : (
      <div className="reader-columns">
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
          {!progress.progressError && progress.savingProgress && (
            <StatusNotice loading>
              {copy.savePending}
            </StatusNotice>
          )}
          <Paper
            component="div"
            variant="outlined"
            className="reader-scroll"
            ref={scrollContainer}
            tabIndex={0}
            aria-label={copy.readerContent}
            onMouseUp={() => notes.captureSelectedText(scrollContainer.current)}
            onKeyUp={() => notes.captureSelectedText(scrollContainer.current)}
          >
            <ReaderContent
              chapterContent={chapterContent}
              chapterLoading={chapterLoading}
              currentPosition={sourcePosition ?? currentPosition}
              copy={copy}
            />
          </Paper>
          {sourcePosition !== null && currentPosition !== null && (
            <SourceVisitNotice
              copy={copy}
              readingPosition={currentPosition}
              onReturn={position.returnToReadingPosition}
              onResumeHere={resumeReadingHere}
            />
          )}
          <Typography className="chapter-position" color="text.secondary">
            {activeChapter?.title || `${copy.chapter} ${(activeChapter?.index ?? 0) + 1}`}
          </Typography>
          <NotesExportPanel
            copy={copy}
            activeNotesPosition={activeNotesPosition}
            loading={exportLoading}
            error={exportError}
            onExport={(format) => void exportNotes(format)}
            onErrorDismiss={dismissExportError}
          />
        </div>

        <NotesPanel
          copy={copy}
          lookupTerm={notes.lookupTerm}
          lookupEntityType={notes.lookupEntityType}
          lookupEntityOptions={notes.lookupEntityOptions}
          selectedTextPosition={notes.selectedTextPosition}
          lookupResponse={notes.lookupResponse}
          lookupError={notes.lookupError}
          lookupLoading={notes.lookupLoading}
          onLookupSubmit={notes.submitLookup}
          onLookupTermChange={notes.changeLookupTerm}
          onLookupClear={notes.clearLookup}
          onLookupRetry={notes.retryLookup}
          onLookupEntityTypeChange={notes.changeLookupEntityType}
          onLookupEntityNameChange={notes.changeLookupEntityName}
          onJumpToSource={position.showSource}
        />
      </div>
      )}
    </section>
  );
}
