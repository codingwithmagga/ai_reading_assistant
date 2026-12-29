import { Typography } from "@mui/material";
import { EntityType } from "./api";
import { EntryList, EntryViewProps } from "./EntryList";
import { entriesOfTypes } from "./entriesOfTypes";
import { ContentView, NotesLoadError } from "./noteBlocks";

const GLOSSARY_TYPES: readonly EntityType[] = ["term", "tool"];

/** The terms and tools a non-fiction book explains, in alphabetical order. */
export function GlossaryView(props: EntryViewProps) {
  const { copy, entities, overview, loading, error } = props;
  if (loading) {
    return <Typography role="status">{copy.loadingGlossary}</Typography>;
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

  const entries = entriesOfTypes(GLOSSARY_TYPES, entities, overview).sort(
    (left, right) =>
      left.canonical_name.localeCompare(right.canonical_name) ||
      left.id.localeCompare(right.id),
  );
  if (entries.length === 0) {
    return <Typography className="empty-state">{copy.noGlossary}</Typography>;
  }

  return (
    <ContentView copy={copy} position={overview?.position ?? null}>
      <EntryList
        bookId={props.bookId}
        copy={copy}
        entries={entries}
        entities={entities}
        overview={overview}
        showType
        showRelationships
        sections={props.sections}
        entityLinks={props.entityLinks}
        onJumpToSource={props.onJumpToSource}
      />
    </ContentView>
  );
}
