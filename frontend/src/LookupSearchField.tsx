import { Fragment } from "react";
import { Autocomplete, Box, ListSubheader, TextField, Typography } from "@mui/material";

import { EntityListItem } from "./api";
import { Copy, getEntityTypeLabel } from "./i18n";

interface Suggestion {
  name: string;
  type: string;
  minor: boolean;
}

/**
 * Every known name and alias once; entries of different types stay apart.
 * Minor entries come last, and a name they share with another entry is not minor.
 */
function toSuggestions(entities: EntityListItem[], copy: Copy): Suggestion[] {
  const suggestions = new Map<string, Suggestion>();
  const minorLast = [
    ...entities.filter((entity) => !entity.minor),
    ...entities.filter((entity) => entity.minor),
  ];
  for (const entity of minorLast) {
    const type = getEntityTypeLabel(entity.type, copy);
    const names = [
      entity.canonical_name,
      ...entity.aliases.map((alias) => alias.alias),
    ];
    for (const name of names) {
      const key = JSON.stringify([name, type]);
      if (!suggestions.has(key)) {
        suggestions.set(key, { name, type, minor: entity.minor ?? false });
      }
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
      groupBy={(option) => (option.minor ? copy.minorEntries : "")}
      renderGroup={({ key, group, children }) =>
        group ? (
          <li key={key}>
            <ListSubheader component="div">{group}</ListSubheader>
            <ul className="lookup-suggestion-group">{children}</ul>
          </li>
        ) : (
          <Fragment key={key}>{children}</Fragment>
        )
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
