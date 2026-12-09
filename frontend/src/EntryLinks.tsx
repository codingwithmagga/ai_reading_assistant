import { useId, useState } from "react";
import { Button, Typography } from "@mui/material";
import { EntityLink, EntityListItem, LookupEntitySummary } from "./api";
import { Copy } from "./i18n";
import { EntityLinksState } from "./useEntityLinks";
import { volumeText } from "./volumeLabels";

function entryName(copy: Copy, entity: LookupEntitySummary): string {
  return `${entity.canonical_name} (${volumeText(copy, entity) ?? copy.currentVolume})`;
}

function linkText(copy: Copy, link: EntityLink): string {
  const template = link.kind === "merge" ? copy.entityLinkMerged : copy.entityLinkSplit;
  return template
    .replace("{a}", entryName(copy, link.entity_a))
    .replace("{b}", entryName(copy, link.entity_b));
}

/**
 * Shows which entities of the series form an entry and lets the user merge it with
 * another entry, detach a member, or undo a manual correction.
 */
export function EntryLinks({
  copy,
  entry,
  candidates,
  state,
}: {
  copy: Copy;
  entry: EntityListItem;
  /** Other entries the user may merge this one with. */
  candidates: EntityListItem[];
  state: EntityLinksState;
}) {
  const selectId = useId();
  const [choice, setChoice] = useState("");
  const members = entry.members ?? [entry];
  const memberIds = new Set(members.map((member) => member.id));
  const corrections = state.links.filter(
    (link) => memberIds.has(link.entity_a.id) || memberIds.has(link.entity_b.id),
  );
  const selected = candidates.some((candidate) => candidate.id === choice) ? choice : "";

  return (
    <div className="entry-links">
      <Typography component="h3" variant="subtitle1">
        {copy.linkedEntries}
      </Typography>
      {members.length > 1 ? (
        <ul>
          {members.map((member) => (
            <li key={member.id}>
              {entryName(copy, member)}{" "}
              <Button
                size="small"
                disabled={state.saving}
                aria-label={copy.detachEntryLabel.replace("{name}", entryName(copy, member))}
                onClick={() => void state.detach(member.id)}
              >
                {copy.detachEntry}
              </Button>
            </li>
          ))}
        </ul>
      ) : (
        <Typography color="text.secondary">{copy.noLinkedEntries}</Typography>
      )}
      {corrections.length > 0 && (
        <>
          <Typography component="h4" variant="subtitle2">
            {copy.entityCorrections}
          </Typography>
          <ul>
            {corrections.map((link) => (
              <li key={link.id}>
                {linkText(copy, link)}{" "}
                <Button
                  size="small"
                  disabled={state.saving}
                  aria-label={copy.undoEntityLinkLabel.replace("{link}", linkText(copy, link))}
                  onClick={() => void state.undo(link.id)}
                >
                  {copy.undoEntityLink}
                </Button>
              </li>
            ))}
          </ul>
        </>
      )}
      {candidates.length > 0 && (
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
                {entryName(copy, candidate)}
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
