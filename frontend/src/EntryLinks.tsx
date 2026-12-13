import { useId, useState } from "react";
import { Button, Typography } from "@mui/material";
import { EntityLink, LookupEntitySummary } from "./api";
import { Copy } from "./i18n";
import { LinkedEntry } from "./mergeCandidates";
import { EntityLinksState } from "./useEntityLinks";
import { volumeText } from "./volumeLabels";

/** Names carry their volume only in a series, where entries can span volumes. */
function entryName(copy: Copy, entity: LookupEntitySummary, inSeries: boolean): string {
  if (!inSeries) {
    return entity.canonical_name;
  }
  return `${entity.canonical_name} (${volumeText(copy, entity) ?? copy.currentVolume})`;
}

function linkText(copy: Copy, link: EntityLink, inSeries: boolean): string {
  const template =
    link.kind === "split"
      ? copy.entityLinkSplit
      : link.position === null
        ? copy.entityLinkMerged
        : copy.entityLinkMergedFrom.replace(
            "{position}",
            `${copy.positionLabel} ${link.position + 1}`,
          );
  return template
    .replace("{a}", entryName(copy, link.entity_a, inSeries))
    .replace("{b}", entryName(copy, link.entity_b, inSeries));
}

/**
 * Shows which entities form an entry and lets the user detach a member or undo a
 * correction. The extraction merges entities of one book from the passage that shows
 * them to be the same; in a series the user can also merge entries across volumes.
 */
export function EntryLinks({
  copy,
  entry,
  candidates,
  state,
  headingLevel = 3,
}: {
  copy: Copy;
  entry: LinkedEntry;
  /** Other entries the user may merge this one with. */
  candidates: LinkedEntry[];
  state: EntityLinksState;
  /** Level of the block heading; its subheading is one level lower. */
  headingLevel?: 3 | 4;
}) {
  const selectId = useId();
  const [choice, setChoice] = useState("");
  const members = entry.members ?? [entry];
  const memberIds = new Set(members.map((member) => member.id));
  const corrections = state.links.filter(
    (link) => memberIds.has(link.entity_a.id) || memberIds.has(link.entity_b.id),
  );
  const selected = candidates.some((candidate) => candidate.id === choice) ? choice : "";
  const { inSeries } = state;
  const name = (entity: LookupEntitySummary) => entryName(copy, entity, inSeries);
  const describe = (link: EntityLink) => linkText(copy, link, inSeries);

  // Outside a series an entry without links offers nothing to correct.
  if (!inSeries && members.length <= 1 && corrections.length === 0) {
    return null;
  }

  return (
    <div className="entry-links">
      <Typography component={headingLevel === 3 ? "h3" : "h4"} variant="subtitle1">
        {inSeries ? copy.linkedEntries : copy.mergedEntries}
      </Typography>
      {members.length > 1 ? (
        <ul>
          {members.map((member) => (
            <li key={member.id}>
              {name(member)}{" "}
              <Button
                size="small"
                disabled={state.saving}
                aria-label={copy.detachEntryLabel.replace("{name}", name(member))}
                onClick={() => void state.detach(member.id)}
              >
                {copy.detachEntry}
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        inSeries && <Typography color="text.secondary">{copy.noLinkedEntries}</Typography>
      )}
      {corrections.length > 0 && (
        <>
          <Typography component={headingLevel === 3 ? "h4" : "h5"} variant="subtitle2">
            {copy.entityCorrections}
          </Typography>
          <ul>
            {corrections.map((link) => (
              <li key={link.id}>
                {describe(link)}{" "}
                <Button
                  size="small"
                  disabled={state.saving}
                  aria-label={copy.undoEntityLinkLabel.replace("{link}", describe(link))}
                  onClick={() => void state.undo(link.id)}
                >
                  {copy.undoEntityLink}
                </Button>
              </li>
            ))}
          </ul>
        </>
      )}
      {inSeries && candidates.length > 0 && (
        <div className="entry-merge">
          <label htmlFor={selectId}>{copy.mergeWith}</label>
          <select
            id={selectId}
            value={selected}
            disabled={state.saving}
            onChange={(event) => setChoice(event.target.value)}
          >
            <option value="">{copy.chooseEntry}</option>
            {candidates.map((candidate) => (
              <option key={candidate.id} value={candidate.id}>
                {name(candidate)}
              </option>
            ))}
          </select>
          <Button
            size="small"
            variant="outlined"
            disabled={state.saving || selected === ""}
            onClick={() => {
              setChoice("");
              void state.merge(entry.id, selected);
            }}
          >
            {copy.mergeEntries}
          </Button>
        </div>
      )}
    </div>
  );
}
