import { Typography } from "@mui/material";
import { ChapterOverviewChapter, ChapterOverviewResponse } from "./api";
import { Copy } from "./i18n";
import {
  CollapsedNotes,
  CollapsibleSection,
  ContentView,
  NoteFact,
  NotesLoadError,
  RelationshipList,
} from "./noteBlocks";
import { ExpandedSections } from "./useExpandedSections";
import { volumeText } from "./volumeLabels";

export function ChapterOverview({
  copy,
  overview,
  loading,
  error,
  sections,
  onRetry,
  onErrorDismiss,
  onJumpToSource,
}: {
  copy: Copy;
  overview: ChapterOverviewResponse | null;
  loading: boolean;
  error: string | null;
  sections: ExpandedSections;
  onRetry: () => void;
  onErrorDismiss: () => void;
  onJumpToSource: (chapterId: string, position: number) => void;
}) {
  if (loading) {
    return <Typography role="status">{copy.loadingChapterOverview}</Typography>;
  }
  if (error) {
    return (
      <NotesLoadError
        copy={copy}
        error={error}
        onRetry={onRetry}
        onDismiss={onErrorDismiss}
      />
    );
  }
  if (!overview || overview.chapters.length === 0) {
    return <Typography className="empty-state">{copy.noChapterOverview}</Typography>;
  }

  return (
    <ContentView copy={copy} position={overview.position}>
      {overview.chapters.map((chapter, index) => (
        <CollapsibleSection
          key={chapter.id}
          id={`overview-${chapter.id}`}
          title={chapter.title || `${copy.chapter} ${chapter.index + 1}`}
          meta={volumeText(copy, chapter) ?? undefined}
          initiallyExpanded={index === overview.chapters.length - 1}
          sections={sections}
        >
          <ChapterEntries
            copy={copy}
            chapter={chapter}
            onJumpToSource={onJumpToSource}
          />
        </CollapsibleSection>
      ))}
    </ContentView>
  );
}

/** A chapter's summary comes first; its single entries stay reachable behind it. */
function ChapterEntries({
  copy,
  chapter,
  onJumpToSource,
}: {
  copy: Copy;
  chapter: ChapterOverviewChapter;
  onJumpToSource: (chapterId: string, position: number) => void;
}) {
  const entries = (
    <>
      <ul className="note-list">
        {chapter.facts.map((fact) => (
          <NoteFact
            key={fact.id}
            copy={copy}
            text={fact.text}
            entityName={fact.entity.canonical_name}
            kind={fact.kind}
            position={fact.position}
            volume={fact}
            sourceExcerpt={fact.source_excerpt}
            onJumpToSource={() => onJumpToSource(chapter.id, fact.position)}
          />
        ))}
      </ul>
      {chapter.relationships.length > 0 && (
        <>
          <Typography component="h3" variant="subtitle1">
            {copy.relationships}
          </Typography>
          <RelationshipList
            copy={copy}
            relationships={chapter.relationships}
            chapters={[chapter]}
            onJumpToSource={onJumpToSource}
          />
        </>
      )}
    </>
  );
  if (chapter.summary === null) {
    return entries;
  }
  const count = chapter.facts.length + chapter.relationships.length;
  return (
    <>
      <p>{chapter.summary}</p>
      {count > 0 && (
        <CollapsedNotes label={copy.showAllEntries.replace("{count}", String(count))}>
          {entries}
        </CollapsedNotes>
      )}
    </>
  );
}
