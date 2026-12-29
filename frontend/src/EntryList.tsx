import { Typography } from "@mui/material";
import { ChapterOverviewResponse, EntityListItem } from "./api";
import { Copy, getEntityTypeLabel } from "./i18n";
import {
  CollapsibleSection,
  EvidenceDetails,
  NoteFact,
  RelationshipList,
  SinceSummary,
  SummaryList,
} from "./noteBlocks";
import { currentSummary, firstSentence, notesSinceSummary, withoutImageMarkers } from "./summaries";
import { EntryLinks } from "./EntryLinks";
import { NoteImages } from "./NoteImages";
import { MergeSuggestions } from "./MergeSuggestions";
import { mergeCandidates } from "./mergeCandidates";
import { ErrorNotice } from "./ErrorNotice";
import { EntityLinksState } from "./useEntityLinks";
import { ExpandedSections } from "./useExpandedSections";
import { positionText, volumeText } from "./volumeLabels";
import { visibleAliases } from "./aliasDisplay";

/** What the views that list entries share; the notes are filtered by the backend. */
export interface EntryViewProps {
  bookId: string;
  copy: Copy;
  /** All known entries; each view picks the types it lists. */
  entities: EntityListItem[];
  overview: ChapterOverviewResponse | null;
  loading: boolean;
  error: string | null;
  sections: ExpandedSections;
  /** Manual merge and split of entries, and entries that may be the same. */
  entityLinks?: EntityLinksState;
  onRetry: () => void;
  onErrorDismiss: () => void;
  onJumpToSource: (chapterId: string, position: number) => void;
}

/** One collapsible section per entry: summary first, facts and corrections behind it. */
export function EntryList({
  bookId,
  copy,
  entries,
  entities,
  overview,
  showType = false,
  showRelationships = false,
  sections,
  entityLinks,
  onJumpToSource,
}: Pick<
  EntryViewProps,
  "bookId" | "copy" | "entities" | "overview" | "sections" | "entityLinks" | "onJumpToSource"
> & {
  /** The entries to show, in display order. */
  entries: EntityListItem[];
  /** Names the type of each entry, where a view mixes types. */
  showType?: boolean;
  showRelationships?: boolean;
}) {
  const chapters = overview?.chapters ?? [];
  return (
    <>
      {entityLinks?.error && (
        <ErrorNotice
          copy={copy}
          message={entityLinks.error}
          onDismiss={entityLinks.dismissError}
        />
      )}
      {entityLinks && (
        <MergeSuggestions
          copy={copy}
          entryIds={entries.map((entry) => entry.id)}
          every
          state={entityLinks}
        />
      )}
      {entries.map((entry) => {
        const relationships = chapters
          .flatMap((chapter) => chapter.relationships)
          .filter(
            ({ entity_a, entity_b }) =>
              entity_a.id === entry.id || entity_b.id === entry.id,
          );
        const facts = chapters
          .flatMap((chapter) =>
            chapter.facts
              .filter((fact) => fact.entity.id === entry.id)
              .map((fact) => ({ fact, chapter })),
          )
          .sort(
            (left, right) =>
              // Earlier volumes first: positions only compare within one book.
              (left.fact.series_volume ?? Infinity) -
                (right.fact.series_volume ?? Infinity) ||
              left.fact.position - right.fact.position ||
              left.fact.id.localeCompare(right.fact.id),
          );
        const renderFacts = (items: typeof facts) => (
          <ul className="note-list">
            {items.map(({ fact, chapter }) => (
              <NoteFact
                key={fact.id}
                copy={copy}
                text={fact.text}
                kind={fact.kind}
                position={fact.position}
                volume={fact}
                sourceExcerpt={fact.source_excerpt}
                onJumpToSource={() => onJumpToSource(chapter.id, fact.position)}
              />
            ))}
          </ul>
        );
        const aliases = visibleAliases(entry.canonical_name, entry.aliases);
        const latest =
          currentSummary(entry.summaries) ?? entry.summaries[entry.summaries.length - 1];
        // Until a summary exists, the first recorded definition explains a term.
        const definition =
          latest?.text ?? facts.find(({ fact }) => fact.kind === "definition")?.fact.text;
        const firstSeen = positionText(copy, entry, entry.first_position);
        const newFacts = new Set(
          notesSinceSummary(
            facts.map((item) => item.fact),
            entry.summaries,
          ),
        );
        const sinceSummary = facts.filter((item) => newFacts.has(item.fact));
        return (
          <CollapsibleSection
            key={entry.id}
            id={`entry-${entry.id}`}
            title={entry.canonical_name}
            meta={
              showType
                ? `${getEntityTypeLabel(entry.type, copy)} · ${firstSeen}`
                : firstSeen
            }
            preview={definition && firstSentence(withoutImageMarkers(definition))}
            initiallyExpanded={false}
            sections={sections}
          >
            {aliases.length > 0 && (
              <>
                <Typography component="h3" variant="subtitle1">
                  {copy.personAliases}
                </Typography>
                <ul>
                  {aliases.map((alias) => (
                    <li key={`${alias.alias}-${alias.first_position}`}>
                      {alias.alias}
                      {volumeText(copy, alias) && ` (${volumeText(copy, alias)})`}
                    </li>
                  ))}
                </ul>
              </>
            )}
            {entry.summaries.length > 0 ? (
              <>
                <SummaryList bookId={bookId} copy={copy} summaries={entry.summaries} />
                <SinceSummary copy={copy} empty={sinceSummary.length === 0}>
                  {renderFacts(sinceSummary)}
                </SinceSummary>
                {facts.length > 0 && (
                  <EvidenceDetails copy={copy} count={facts.length}>
                    {renderFacts(facts)}
                  </EvidenceDetails>
                )}
              </>
            ) : (
              <>
                <Typography component="h3" variant="subtitle1">
                  {copy.personFacts}
                </Typography>
                {facts.length === 0 ? (
                  <Typography color="text.secondary">{copy.noPersonFacts}</Typography>
                ) : (
                  renderFacts(facts)
                )}
              </>
            )}
            <NoteImages
              bookId={bookId}
              copy={copy}
              facts={facts.map(({ fact }) => fact)}
              summaries={entry.summaries}
              headingLevel={3}
            />
            {showRelationships && relationships.length > 0 && (
              <>
                <Typography component="h3" variant="subtitle1">
                  {copy.relationships}
                </Typography>
                <RelationshipList
                  copy={copy}
                  relationships={relationships}
                  chapters={chapters}
                  onJumpToSource={onJumpToSource}
                />
              </>
            )}
            {entityLinks && entities.includes(entry) && (
              <EntryLinks
                copy={copy}
                entry={entry}
                candidates={mergeCandidates(entry, entities)}
                state={entityLinks}
              />
            )}
          </CollapsibleSection>
        );
      })}
    </>
  );
}
