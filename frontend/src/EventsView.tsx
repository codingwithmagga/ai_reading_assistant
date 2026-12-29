import { useEffect, useState } from "react";
import { Typography } from "@mui/material";
import { RecapEvent, Summary, VolumeLabel, getBookRecap } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import {
  CollapsibleSection,
  ContentView,
  EvidenceDetails,
  NoteFact,
  NotesLoadError,
  SinceSummary,
  SummaryList,
  SummaryParagraphs,
} from "./noteBlocks";
import { notesSinceSummary } from "./summaries";
import { ExpandedSections } from "./useExpandedSections";
import { volumeText } from "./volumeLabels";

interface EventsViewProps {
  bookId: string;
  position: number | null;
  copy: Copy;
  sections: ExpandedSections;
  onJumpToSource: (chapterId: string, position: number) => void;
}

/** Groups the events, which arrive in reading order, by chapter. */
function groupByChapter(events: RecapEvent[]) {
  const chapters = new Map<
    string,
    {
      id: string;
      index: number;
      title: string | null;
      volume: VolumeLabel;
      events: RecapEvent[];
    }
  >();
  for (const event of events) {
    const chapter = chapters.get(event.chapter_id) ?? {
      id: event.chapter_id,
      index: event.chapter_index,
      title: event.chapter_title,
      volume: event,
      events: [],
    };
    chapter.events.push(event);
    chapters.set(event.chapter_id, chapter);
  }
  return Array.from(chapters.values());
}

export function EventsView({
  bookId,
  position,
  copy,
  sections,
  onJumpToSource,
}: EventsViewProps) {
  const [recap, setRecap] = useState<{
    bookId: string;
    position: number;
    storySummaries: Summary[];
    chapterSummaries: Summary[];
    events: RecapEvent[];
  } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  // Events of another position could reveal later content.
  const shown =
    recap?.bookId === bookId && recap.position === position ? recap : null;
  const [loading, setLoading] = useState(position !== null);

  useEffect(() => {
    if (!bookId || position === null) {
      setRecap(null);
      return;
    }

    let active = true;
    const loadEvents = async () => {
      setLoading(true);
      setError(null);
      try {
        const response = await getBookRecap(bookId, position);
        if (active) {
          setRecap({
            bookId,
            position,
            storySummaries: response.story_summaries,
            chapterSummaries: response.chapter_summaries,
            events: response.events,
          });
        }
      } catch (err) {
        if (active) {
          setError(getErrorMessage(err, copy));
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    void loadEvents();
    return () => {
      active = false;
    };
  }, [bookId, position, copy, attempt]);

  if (position === null) {
    return (
      <Typography className="empty-state">{copy.notesPosition}</Typography>
    );
  }
  if (loading) {
    return <Typography role="status">{copy.loadingRecap}</Typography>;
  }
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
  if (
    !shown ||
    (shown.events.length === 0 &&
      shown.storySummaries.length === 0 &&
      shown.chapterSummaries.length === 0)
  ) {
    return <Typography className="empty-state">{copy.noRecapEvents}</Typography>;
  }

  const renderEvent = (event: RecapEvent) => (
    <NoteFact
      key={event.id}
      copy={copy}
      text={event.text}
      entityName={event.entity.canonical_name}
      position={event.position}
      volume={event}
      sourceExcerpt={event.source_excerpt}
      onJumpToSource={() => onJumpToSource(event.chapter_id, event.position)}
    />
  );
  const chapters = groupByChapter(shown.events);
  const chapterSections = chapters.map(({ id, index, title, volume, events }, order) => (
    <CollapsibleSection
      key={id}
      id={`events-${id}`}
      title={title || `${copy.chapter} ${index + 1}`}
      meta={volumeText(copy, volume) ?? undefined}
      initiallyExpanded={order === chapters.length - 1}
      sections={sections}
    >
      <ul className="note-list">{events.map(renderEvent)}</ul>
    </CollapsibleSection>
  ));
  const chapterSummaries = shown.chapterSummaries.length > 0 && (
    <ChapterSummaries copy={copy} summaries={shown.chapterSummaries} sections={sections} />
  );
  if (shown.storySummaries.length === 0) {
    return (
      <ContentView copy={copy} position={shown.position}>
        {chapterSummaries}
        {chapterSections}
      </ContentView>
    );
  }

  const sinceSummary = notesSinceSummary(shown.events, shown.storySummaries);
  return (
    <ContentView copy={copy} position={shown.position}>
      <section className="story-summary">
        <SummaryList bookId={bookId} copy={copy} summaries={shown.storySummaries} />
        <SinceSummary copy={copy} empty={sinceSummary.length === 0}>
          <ul className="note-list">{sinceSummary.map(renderEvent)}</ul>
        </SinceSummary>
        {chapterSummaries}
        {shown.events.length > 0 && (
          <EvidenceDetails copy={copy} count={shown.events.length}>
            {chapterSections}
          </EvidenceDetails>
        )}
      </section>
    </ContentView>
  );
}

/** One collapsible recap per completed chapter; the latest one starts open. */
function ChapterSummaries({
  copy,
  summaries,
  sections,
}: {
  copy: Copy;
  summaries: Summary[];
  sections: ExpandedSections;
}) {
  return (
    <section className="chapter-summaries" aria-labelledby="chapter-summaries-heading">
      <Typography id="chapter-summaries-heading" component="h3" variant="subtitle1">
        {copy.chapterSummaries}
      </Typography>
      {summaries.map((summary, order) => (
        <CollapsibleSection
          key={summary.chapter_id}
          id={`chapter-summary-${summary.chapter_id}`}
          title={summary.chapter_title || `${copy.chapter} ${summary.chapter_index + 1}`}
          initiallyExpanded={order === summaries.length - 1}
          sections={sections}
        >
          <SummaryParagraphs text={summary.text} />
        </CollapsibleSection>
      ))}
    </section>
  );
}
