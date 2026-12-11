import { Typography } from "@mui/material";
import { ChapterOverviewResponse, EntityListItem } from "./api";
import { Copy } from "./i18n";
import {
  CollapsibleSection,
  ContentView,
  EvidenceDetails,
  NoteFact,
  NotesLoadError,
  RelationshipList,
  SinceSummary,
  SummaryList,
} from "./noteBlocks";
import { currentSummary, firstSentence, notesSinceSummary } from "./summaries";
import { EntryLinks } from "./EntryLinks";
import { mergeCandidates } from "./mergeCandidates";
import { ErrorNotice } from "./ErrorNotice";
import { EntityLinksState } from "./useEntityLinks";
import { ExpandedSections } from "./useExpandedSections";
import { positionText, volumeText } from "./volumeLabels";
import { visibleAliases } from "./aliasDisplay";

export function DiscoveredPersons({
  copy,
  persons,
  overview,
  loading,
  error,
  sections,
  entityLinks,
  onRetry,
  onErrorDismiss,
  onJumpToSource,
}: {
  copy: Copy;
  persons: EntityListItem[];
  overview: ChapterOverviewResponse | null;
  loading: boolean;
  error: string | null;
  sections: ExpandedSections;
  /** Manual merge and split of entries; only for books of a series. */
  entityLinks?: EntityLinksState;
  onRetry: () => void;
  onErrorDismiss: () => void;
  onJumpToSource: (chapterId: string, position: number) => void;
}) {
  if (loading) {
    return <Typography role="status">{copy.loadingDiscoveredPersons}</Typography>;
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

  const listedPersons = persons.filter((person) => person.type === "person");
  const peopleById = new Map(listedPersons.map((person) => [person.id, person]));
  for (const chapter of overview?.chapters ?? []) {
    for (const fact of chapter.facts) {
      if (
        fact.entity.type === "person" &&
        !peopleById.has(fact.entity.id)
      ) {
        peopleById.set(fact.entity.id, {
          id: fact.entity.id,
          type: "person",
          canonical_name: fact.entity.canonical_name,
          first_position: fact.entity.first_position,
          aliases: [],
          summaries: [],
        });
      }
    }
  }
  const people = Array.from(peopleById.values()).sort(
    (left, right) =>
      // Entries of earlier volumes come first; positions only compare within a book.
      (left.series_volume ?? Infinity) - (right.series_volume ?? Infinity) ||
      left.first_position - right.first_position ||
      left.canonical_name.localeCompare(right.canonical_name) ||
      left.id.localeCompare(right.id),
  );

  if (people.length === 0) {
    return <Typography className="empty-state">{copy.noDiscoveredPersons}</Typography>;
  }

  const relationships = (overview?.chapters ?? [])
    .flatMap((chapter) => chapter.relationships)
    .filter(
      (relationship) =>
        relationship.entity_a.type === "person" &&
        relationship.entity_b.type === "person",
    );

  return (
    <ContentView copy={copy} position={overview?.position ?? null}>
      {entityLinks?.error && (
        <ErrorNotice
          copy={copy}
          message={entityLinks.error}
          onDismiss={entityLinks.dismissError}
        />
      )}
      {people.map((person) => {
        const facts = (overview?.chapters ?? [])
          .flatMap((chapter) =>
            chapter.facts
              .filter((fact) => fact.entity.id === person.id)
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
        const aliases = visibleAliases(person.canonical_name, person.aliases);
        const latest =
          currentSummary(person.summaries) ?? person.summaries[person.summaries.length - 1];
        const newFacts = new Set(
          notesSinceSummary(
            facts.map((item) => item.fact),
            person.summaries,
          ),
        );
        const sinceSummary = facts.filter((item) => newFacts.has(item.fact));
        return (
          <CollapsibleSection
            key={person.id}
            id={`person-${person.id}`}
            title={person.canonical_name}
            meta={positionText(copy, person, person.first_position)}
            preview={latest && firstSentence(latest.text)}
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
            {person.summaries.length > 0 ? (
              <>
                <SummaryList copy={copy} summaries={person.summaries} />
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
            {entityLinks && listedPersons.includes(person) && (
              <EntryLinks
                copy={copy}
                entry={person}
                candidates={mergeCandidates(person, listedPersons)}
                state={entityLinks}
              />
            )}
          </CollapsibleSection>
        );
      })}
      <CollapsibleSection
        id="person-relationships"
        title={copy.personRelationships}
        initiallyExpanded={false}
        sections={sections}
      >
        {relationships.length === 0 ? (
          <Typography color="text.secondary">{copy.noPersonRelationships}</Typography>
        ) : (
          <RelationshipList
            copy={copy}
            relationships={relationships}
            chapters={overview?.chapters ?? []}
            onJumpToSource={onJumpToSource}
          />
        )}
      </CollapsibleSection>
    </ContentView>
  );
}
