import { Typography } from "@mui/material";
import { ChapterOverviewResponse, EntityListItem } from "./api";
import { Copy } from "./i18n";
import {
  CollapsibleSection,
  ContentView,
  NoteFact,
  NotesLoadError,
  RelationshipList,
} from "./noteBlocks";
import { ExpandedSections } from "./useExpandedSections";
import { positionText, volumeText } from "./volumeLabels";

export function DiscoveredPersons({
  copy,
  persons,
  overview,
  loading,
  error,
  sections,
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

  const peopleById = new Map(
    persons
      .filter((person) => person.type === "person")
      .map((person) => [person.id, person]),
  );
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
        return (
          <CollapsibleSection
            key={person.id}
            id={`person-${person.id}`}
            title={person.canonical_name}
            meta={positionText(copy, person, person.first_position)}
            initiallyExpanded={false}
            sections={sections}
          >
            {person.aliases.length > 0 && (
              <>
                <Typography component="h3" variant="subtitle1">
                  {copy.personAliases}
                </Typography>
                <ul>
                  {person.aliases.map((alias) => (
                    <li key={`${alias.alias}-${alias.first_position}`}>
                      {alias.alias}
                      {volumeText(copy, alias) && ` (${volumeText(copy, alias)})`}
                    </li>
                  ))}
                </ul>
              </>
            )}
            <Typography component="h3" variant="subtitle1">
              {copy.personFacts}
            </Typography>
            {facts.length === 0 ? (
              <Typography color="text.secondary">{copy.noPersonFacts}</Typography>
            ) : (
              <ul className="note-list">
                {facts.map(({ fact, chapter }) => (
                  <NoteFact
                    key={fact.id}
                    copy={copy}
                    text={fact.text}
                    kind={fact.kind}
                    position={fact.position}
                    volume={fact}
                    sourceExcerpt={fact.source_excerpt}
                    onJumpToSource={() =>
                      onJumpToSource(chapter.id, fact.position)
                    }
                  />
                ))}
              </ul>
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
