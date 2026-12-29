import { Typography } from "@mui/material";
import { EntityType } from "./api";
import { EntryList, EntryViewProps } from "./EntryList";
import { entriesOfTypes } from "./entriesOfTypes";
import {
  CollapsibleSection,
  ContentView,
  NotesLoadError,
  RelationshipList,
} from "./noteBlocks";

export function DiscoveredPersons({
  types,
  ...props
}: EntryViewProps & {
  /** Persons, and for non-fiction also the organizations. */
  types: readonly EntityType[];
}) {
  const { copy, entities, overview, loading, error, sections, onJumpToSource } = props;
  if (loading) {
    return <Typography role="status">{copy.loadingDiscoveredPersons}</Typography>;
  }
  if (error) {
    return (
      <NotesLoadError
        copy={copy}
        error={error}
        onRetry={props.onRetry}
        onDismiss={props.onErrorDismiss}
      />
    );
  }

  const people = entriesOfTypes(types, entities, overview).sort(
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
        types.includes(relationship.entity_a.type) &&
        types.includes(relationship.entity_b.type),
    );

  return (
    <ContentView copy={copy} position={overview?.position ?? null}>
      <EntryList
        bookId={props.bookId}
        copy={copy}
        entries={people}
        entities={entities}
        overview={overview}
        showType={types.length > 1}
        sections={sections}
        entityLinks={props.entityLinks}
        onJumpToSource={onJumpToSource}
      />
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
