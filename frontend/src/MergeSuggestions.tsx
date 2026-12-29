import { Button, Typography } from "@mui/material";
import { Copy } from "./i18n";
import { EntityLinksState } from "./useEntityLinks";
import { entryName } from "./volumeLabels";

/**
 * Entries that may be the same, for the user to merge or to keep apart. Shows only the
 * suggestions about `entryIds`: with `every`, both entries must be among them.
 */
export function MergeSuggestions({
  copy,
  entryIds,
  every = false,
  state,
  headingLevel = 3,
}: {
  copy: Copy;
  entryIds: string[];
  every?: boolean;
  state: EntityLinksState;
  headingLevel?: 3 | 4;
}) {
  const suggestions = state.suggestions.filter(({ entity_a, entity_b }) => {
    const shown = [entity_a.id, entity_b.id].map((id) => entryIds.includes(id));
    return every ? shown.every(Boolean) : shown.some(Boolean);
  });
  if (suggestions.length === 0) {
    return null;
  }
  return (
    <div className="merge-suggestions">
      <Typography component={headingLevel === 3 ? "h3" : "h4"} variant="subtitle1">
        {copy.mergeSuggestions}
      </Typography>
      <Typography color="text.secondary">{copy.mergeSuggestionsHint}</Typography>
      <ul className="note-list">
        {suggestions.map(({ entity_a, entity_b }) => {
          const pair = copy.mergeSuggestionPair
            .replace("{a}", () => entryName(copy, entity_a, state.inSeries))
            .replace("{b}", () => entryName(copy, entity_b, state.inSeries));
          return (
            <li key={`${entity_a.id}:${entity_b.id}`}>
              {pair}{" "}
              <Button
                size="small"
                variant="outlined"
                disabled={state.saving}
                aria-label={`${copy.mergeEntries}: ${pair}`}
                onClick={() => void state.merge(entity_a.id, entity_b.id)}
              >
                {copy.mergeEntries}
              </Button>{" "}
              <Button
                size="small"
                disabled={state.saving}
                aria-label={`${copy.keepEntriesApart}: ${pair}`}
                onClick={() => void state.keepApart(entity_a.id, entity_b.id)}
              >
                {copy.keepEntriesApart}
              </Button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
