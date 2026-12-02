import { useEffect, useState } from "react";
import { Typography } from "@mui/material";
import { RecapEvent, VolumeLabel, getBookRecap } from "./api";
import { Copy, getErrorMessage } from "./i18n";
import {
  CollapsibleSection,
  ContentView,
  NoteFact,
  NotesLoadError,
} from "./noteBlocks";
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
          setRecap({ bookId, position, events: response.events });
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
  if (!shown || shown.events.length === 0) {
    return <Typography className="empty-state">{copy.noRecapEvents}</Typography>;
  }

  const chapters = groupByChapter(shown.events);
  return (
    <ContentView copy={copy} position={shown.position}>
      {chapters.map(({ id, index, title, volume, events }, order) => (
        <CollapsibleSection
          key={id}
          id={`events-${id}`}
          title={title || `${copy.chapter} ${index + 1}`}
          meta={volumeText(copy, volume) ?? undefined}
          initiallyExpanded={order === chapters.length - 1}
          sections={sections}
        >
          <ul className="note-list">
            {events.map((event) => (
              <NoteFact
                key={event.id}
                copy={copy}
                text={event.text}
                entityName={event.entity.canonical_name}
                position={event.position}
                volume={event}
                sourceExcerpt={event.source_excerpt}
                onJumpToSource={() => onJumpToSource(id, event.position)}
              />
            ))}
          </ul>
        </CollapsibleSection>
      ))}
    </ContentView>
  );
}
