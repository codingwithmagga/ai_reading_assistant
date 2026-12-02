import { ReactNode } from "react";
import {
  Accordion,
  AccordionDetails,
  AccordionSummary,
  Button,
  Typography,
} from "@mui/material";
import { FactKind, LookupRelationship, VolumeLabel } from "./api";
import { ErrorNotice } from "./ErrorNotice";
import { Copy } from "./i18n";
import { ExpandedSections } from "./useExpandedSections";
import { isFromEarlierVolume, positionText } from "./volumeLabels";

/** Building blocks shared by the chapter, persons, and events views. */

export function ContentView({
  copy,
  position,
  children,
}: {
  copy: Copy;
  /** Unknown while only the person list could be loaded. */
  position: number | null;
  children: ReactNode;
}) {
  return (
    <div className="content-view" aria-live="polite">
      {position !== null && (
        <Typography color="text.secondary">
          {copy.viewPositionPrefix} {position + 1}
        </Typography>
      )}
      <div>{children}</div>
    </div>
  );
}

export function NotesLoadError({
  copy,
  error,
  onRetry,
  onDismiss,
}: {
  copy: Copy;
  error: string;
  onRetry: () => void;
  onDismiss: () => void;
}) {
  return (
    <ErrorNotice
      copy={copy}
      message={`${copy.notesLoadFailed} ${error}`}
      onDismiss={onDismiss}
    >
      <Button size="small" variant="outlined" onClick={onRetry}>
        {copy.retry}
      </Button>
    </ErrorNotice>
  );
}

export function CollapsibleSection({
  id,
  title,
  meta,
  initiallyExpanded,
  sections,
  children,
}: {
  id: string;
  title: string;
  meta?: string;
  initiallyExpanded: boolean;
  sections: ExpandedSections;
  children: ReactNode;
}) {
  return (
    <Accordion
      variant="outlined"
      disableGutters
      className="note-section"
      expanded={sections.isExpanded(id, initiallyExpanded)}
      onChange={(_, expanded) => sections.setExpanded(id, expanded)}
      slotProps={{
        heading: { component: "h2" },
        transition: { unmountOnExit: true },
      }}
    >
      <AccordionSummary
        id={`${id}-header`}
        aria-controls={`${id}-content`}
        expandIcon={<span className="note-section-icon" aria-hidden="true" />}
      >
        <Typography component="span" variant="h6">
          {title}
        </Typography>
        {meta && (
          <Typography component="span" variant="body2" color="text.secondary">
            {meta}
          </Typography>
        )}
      </AccordionSummary>
      <AccordionDetails>{children}</AccordionDetails>
    </Accordion>
  );
}

export function NoteFact({
  copy,
  text,
  entityName,
  kind,
  position,
  volume = {},
  sourceExcerpt,
  onJumpToSource,
}: {
  copy: Copy;
  text: string;
  /** Omitted where the surrounding block already names the entity. */
  entityName?: string;
  /** Omitted where all facts are of the same kind. */
  kind?: FactKind;
  position: number;
  /** Set for notes of an earlier volume, which cannot be opened from this book. */
  volume?: VolumeLabel;
  sourceExcerpt: string;
  onJumpToSource: () => void;
}) {
  return (
    <li>
      <p>
        {entityName && <strong>{entityName}: </strong>}
        {text}
      </p>
      <Typography component="p" variant="body2" color="text.secondary">
        {kind && `${copy.factKinds[kind]} · `}
        {positionText(copy, volume, position)}
      </Typography>
      <details className="source-excerpt">
        <summary>{copy.source}</summary>
        <blockquote>{sourceExcerpt}</blockquote>
        {!isFromEarlierVolume(volume) && (
          <Button size="small" variant="outlined" onClick={onJumpToSource}>
            {copy.jumpToSource}
          </Button>
        )}
      </details>
    </li>
  );
}

export function RelationshipList({
  copy,
  relationships,
  chapters,
  onJumpToSource,
}: {
  copy: Copy;
  relationships: LookupRelationship[];
  /** Used to find the chapter of a relationship's passage. */
  chapters: (VolumeLabel & {
    id: string;
    start_position: number;
    end_position: number;
  })[];
  onJumpToSource: (chapterId: string, position: number) => void;
}) {
  return (
    <ul className="note-list">
      {relationships.map((relationship) => {
        // Positions only compare within one volume.
        const chapter = chapters.find(
          (item) =>
            (item.series_volume ?? null) === (relationship.series_volume ?? null) &&
            item.start_position <= relationship.position &&
            relationship.position <= item.end_position,
        );
        return (
          <li key={relationship.id}>
            <span>
              {relationship.entity_a.canonical_name} {relationship.label}{" "}
              {relationship.entity_b.canonical_name}
            </span>{" "}
            <Typography component="span" variant="body2" color="text.secondary">
              · {positionText(copy, relationship, relationship.position)}
            </Typography>
            {chapter && !isFromEarlierVolume(relationship) && (
              <Button
                size="small"
                variant="text"
                onClick={() =>
                  onJumpToSource(chapter.id, relationship.position)
                }
              >
                {copy.jumpToSource}
              </Button>
            )}
          </li>
        );
      })}
    </ul>
  );
}
