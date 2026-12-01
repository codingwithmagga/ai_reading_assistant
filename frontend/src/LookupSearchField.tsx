import { Autocomplete, Box, TextField, Typography } from "@mui/material";

import { EntityListItem } from "./api";
import { Copy, getEntityTypeLabel } from "./i18n";

interface Suggestion {
  name: string;
  type: string;
}

/** Every known name and alias once; entries of different types stay apart. */
function toSuggestions(entities: EntityListItem[], copy: Copy): Suggestion[] {
  const suggestions = new Map<string, Suggestion>();
  for (const entity of entities) {
    const type = getEntityTypeLabel(entity.type, copy);
    const names = [
      entity.canonical_name,
      ...entity.aliases.map((alias) => alias.alias),
    ];
    for (const name of names) {
      suggestions.set(JSON.stringify([name, type]), { name, type });
    }
  }
  return [...suggestions.values()];
}

/** Free text with the names known at the notes position as suggestions. */
export function LookupSearchField({
  copy,
  term,
  entities,
  onTermChange,
  onSuggestionChosen,
}: {
  copy: Copy;
  term: string;
  entities: EntityListItem[];
  onTermChange: (value: string) => void;
  onSuggestionChosen: (name: string) => void;
}) {
  return (
    <Autocomplete<Suggestion, false, false, true>
      freeSolo
      options={toSuggestions(entities, copy)}
      getOptionLabel={(option) =>
        typeof option === "string" ? option : option.name
      }
      getOptionKey={(option) =>
        typeof option === "string" ? option : `${option.name}-${option.type}`
      }
      // No kept value, so that the same suggestion can be chosen again.
      value={null}
      inputValue={term}
      onInputChange={(_, value, reason) => {
        // "reset" would overwrite the term with the empty value above.
        if (reason !== "reset") {
          onTermChange(value);
        }
      }}
      // Submitted free text reaches the surrounding form instead.
      onChange={(_, option) => {
        if (option && typeof option !== "string") {
          onSuggestionChosen(option.name);
        }
      }}
      renderOption={({ key, ...props }, option) => (
        <Box
          component="li"
          key={key}
          {...props}
          className={`${props.className} lookup-suggestion`}
        >
          <span>{option.name}</span>
          <Typography component="span" variant="body2" color="text.secondary">
            {option.type}
          </Typography>
        </Box>
      )}
      renderInput={(params) => (
        <TextField
          {...params}
          size="small"
          label={copy.searchEntity}
          helperText={copy.exactMatchHelp}
        />
      )}
    />
  );
}
