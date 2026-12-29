import { FormEventHandler, ReactNode } from "react";
import { Button, FormControlLabel, FormHelperText, Stack, Switch, Typography } from "@mui/material";
import {
  ChapterContent,
  EntityListItem,
  EntityLookupResponse,
  LookupFact,
  Paragraph,
  RichTextSegment,
} from "./api";
import { Copy, getEntityTypeLabel } from "./i18n";
import { BookImage } from "./BookImage";
import { ErrorNotice } from "./ErrorNotice";
import { LookupSearchField } from "./LookupSearchField";
import { EntryLinks } from "./EntryLinks";
import { mergeCandidates } from "./mergeCandidates";
import { EvidenceDetails, SinceSummary, SummaryList } from "./noteBlocks";
import { EntityLinksState } from "./useEntityLinks";
import { WholeBookLookupState } from "./useWholeBookLookup";
import { notesSinceSummary } from "./summaries";
import { isFromEarlierVolume, positionText, volumeText } from "./volumeLabels";
import { visibleAliases } from "./aliasDisplay";

/** What the images in a text need besides their segment. */
interface ImageContext {
  bookId: string;
  copy: Copy;
}

function RichTextSegmentView({
  segment,
  bookId,
  copy,
}: ImageContext & { segment: RichTextSegment }) {
  if (segment.image_id) {
    return (
      <BookImage
        bookId={bookId}
        imageId={segment.image_id}
        segment={segment}
        copy={copy}
      />
    );
  }
  let content: ReactNode = segment.text;
  if (segment.sup) {
    content = <sup>{content}</sup>;
  }
  if (segment.sub) {
    content = <sub>{content}</sub>;
  }
  if (segment.code) {
    content = <code>{content}</code>;
  }
  if (segment.strike) {
    content = <s>{content}</s>;
  }
  if (segment.underline) {
    content = <u>{content}</u>;
  }
  if (segment.italic) {
    content = <em>{content}</em>;
  }
  if (segment.bold) {
    content = <strong>{content}</strong>;
  }
  return <>{content}</>;
}

function RichText({
  segments,
  ...images
}: ImageContext & { segments: RichTextSegment[] }) {
  return (
    <>
      {segments.map((segment, index) => (
        <RichTextSegmentView key={index} segment={segment} {...images} />
      ))}
    </>
  );
}

/**
 * The parser marks every segment of a code listing as code. Code without a line
 * break stays a normal paragraph so that it wraps: listings of books imported
 * before the layout was kept are one long line.
 */
function isCodeListing({ text, rich_text }: Paragraph): boolean {
  return Boolean(
    text.includes("\n") &&
      rich_text?.length &&
      rich_text.every((segment) => segment.code),
  );
}

type TableSegment = RichTextSegment & { row: number; column: number };

/** The segments of a table, or null for any other paragraph. */
function tableSegments({ rich_text }: Paragraph): TableSegment[] | null {
  const isInTable = (segment: RichTextSegment): segment is TableSegment =>
    typeof segment.row === "number" && typeof segment.column === "number";
  return rich_text?.length && rich_text.every(isInTable) ? rich_text : null;
}

function groupBy(
  segments: TableSegment[],
  key: "row" | "column",
): TableSegment[][] {
  const groups = new Map<number, TableSegment[]>();
  for (const segment of segments) {
    groups.set(segment[key], [...(groups.get(segment[key]) ?? []), segment]);
  }
  return [...groups.values()];
}

function BookTable({
  segments,
  ...images
}: ImageContext & { segments: TableSegment[] }) {
  return (
    <table>
      <tbody>
        {groupBy(segments, "row").map((row) => (
          <tr key={row[0].row}>
            {groupBy(row, "column").map((cell) => {
              const [{ column, header, colspan, rowspan }] = cell;
              const CellTag = header ? "th" : "td";
              return (
                <CellTag key={column} colSpan={colspan} rowSpan={rowspan}>
                  <RichText segments={cell} {...images} />
                </CellTag>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function ReaderContent({
  chapterContent,
  chapterLoading,
  currentPosition,
  copy,
}: {
  chapterContent: ChapterContent | null;
  chapterLoading: boolean;
  currentPosition: number | null;
  copy: Copy;
}) {
  if (chapterLoading) {
    return <p role="status">{copy.loadingChapter}</p>;
  }

  if (!chapterContent) {
    return null;
  }

  return (
    <article>
      <Typography component="h3" variant="h6">
        {chapterContent.title || `${copy.chapter} ${chapterContent.index + 1}`}
      </Typography>
      {chapterContent.paragraphs.map((paragraph) => {
        const images = { bookId: chapterContent.book_id, copy };
        const paragraphProps = {
          id: `paragraph-${paragraph.position}`,
          "data-reading-position": paragraph.position,
          "aria-current":
            currentPosition === paragraph.position
              ? ("location" as const)
              : undefined,
        };
        const table = tableSegments(paragraph);
        if (table) {
          return (
            <div key={paragraph.id} className="book-table" {...paragraphProps}>
              <BookTable segments={table} {...images} />
            </div>
          );
        }
        const caption = paragraph.rich_text?.filter((segment) => segment.caption);
        if (caption?.length) {
          return (
            <figure key={paragraph.id} {...paragraphProps}>
              <RichText
                segments={paragraph.rich_text!.filter((segment) => !segment.caption)}
                {...images}
              />
              <figcaption>
                <RichText segments={caption} {...images} />
              </figcaption>
            </figure>
          );
        }
        const ParagraphTag = isCodeListing(paragraph) ? "pre" : "p";
        return (
          <ParagraphTag key={paragraph.id} {...paragraphProps}>
            {paragraph.rich_text?.length ? (
              <RichText segments={paragraph.rich_text} {...images} />
            ) : (
              paragraph.text
            )}
          </ParagraphTag>
        );
      })}
    </article>
  );
}

interface NotesPanelProps {
  copy: Copy;
  lookupTerm: string;
  lookupEntityOptions: EntityListItem[];
  selectedTextPosition: number | null;
  lookupResponse: EntityLookupResponse | null;
  lookupError: string | null;
  lookupLoading: boolean;
  onLookupSubmit: FormEventHandler<HTMLFormElement>;
  onLookupTermChange: (value: string) => void;
  onLookupClear: () => void;
  onLookupRetry: () => void;
  onLookupSuggestionChosen: (name: string) => void;
  onJumpToSource: (chapterId: string, position: number) => void;
  /** Manual merge and split; only for a series book and a lookup at the notes position. */
  entityLinks?: EntityLinksState;
  wholeBook: WholeBookLookupState;
}

export function NotesPanel({
  copy,
  lookupTerm,
  lookupEntityOptions,
  selectedTextPosition,
  lookupResponse,
  lookupError,
  lookupLoading,
  onLookupSubmit,
  onLookupTermChange,
  onLookupClear,
  onLookupRetry,
  onLookupSuggestionChosen,
  onJumpToSource,
  entityLinks,
  wholeBook,
}: NotesPanelProps) {
  return (
    <div className="notes-panel">
      {wholeBook.available && (
        <WholeBookLookupSwitch copy={copy} wholeBook={wholeBook} />
      )}
      <form className="lookup-form" onSubmit={onLookupSubmit}>
        <LookupSearchField
          copy={copy}
          term={lookupTerm}
          entities={lookupEntityOptions}
          onTermChange={onLookupTermChange}
          onSuggestionChosen={onLookupSuggestionChosen}
        />
        {selectedTextPosition !== null && (
          <p className="selection-context" role="status">
            {copy.selectionAtPosition.replace(
              "{position}",
              String(selectedTextPosition + 1),
            )}
          </p>
        )}
        <Stack direction="row" spacing={1} flexWrap="wrap" className="lookup-actions">
          <Button type="submit" variant="contained" disabled={lookupLoading}>
            {lookupLoading ? copy.searchLoading : copy.search}
          </Button>
          <Button
            variant="outlined"
            onClick={onLookupClear}
            disabled={!lookupTerm && !lookupResponse && !lookupError}
          >
            {copy.clearSearch}
          </Button>
        </Stack>
      </form>
      {lookupError && (
        <ErrorNotice
          copy={copy}
          message={`${copy.searchFailed} ${lookupError}`}
          onDismiss={onLookupClear}
        >
          <Button
            size="small"
            variant="outlined"
            onClick={onLookupRetry}
            disabled={lookupLoading}
          >
            {copy.retry}
          </Button>
        </ErrorNotice>
      )}
      {lookupLoading && (
        <Typography role="status">{copy.searchLoading}</Typography>
      )}
      {entityLinks?.error && (
        <ErrorNotice
          copy={copy}
          message={entityLinks.error}
          onDismiss={entityLinks.dismissError}
        />
      )}
      {lookupResponse && lookupResponse.matches.length === 0 && (
        <Typography className="empty-state" role="status">
          {copy.noSearchMatches}
        </Typography>
      )}
      {lookupResponse && lookupResponse.matches.length > 0 && (
        <div className="lookup-results" aria-live="polite">
          {lookupResponse.matches.map((match) => {
            const aliases = visibleAliases(match.entity.canonical_name, match.aliases);
            return (
              <article className="lookup-match" key={match.entity.id}>
                <h3>{match.entity.canonical_name}</h3>
                <p className="entity-type">
                  {getEntityTypeLabel(match.entity.type, copy)}
                  {volumeText(copy, match.entity) &&
                    ` · ${volumeText(copy, match.entity)}`}
                </p>
                {aliases.length > 0 && (
                  <p>
                    <strong>{copy.aliases}:</strong>{" "}
                    {aliases
                      .map((alias) => {
                        const volume = volumeText(copy, alias);
                        return volume ? `${alias.alias} (${volume})` : alias.alias;
                      })
                      .join(", ")}
                  </p>
                )}
                {match.summaries.length > 0 ? (
                  <>
                    <SummaryList copy={copy} summaries={match.summaries} />
                    <SinceSummary
                      copy={copy}
                      empty={notesSinceSummary(match.facts, match.summaries).length === 0}
                    >
                      <LookupFactList
                        copy={copy}
                        facts={notesSinceSummary(match.facts, match.summaries)}
                        onJumpToSource={onJumpToSource}
                      />
                    </SinceSummary>
                    {match.facts.length > 0 && (
                      <EvidenceDetails copy={copy} count={match.facts.length}>
                        <LookupFactList
                          copy={copy}
                          facts={match.facts}
                          onJumpToSource={onJumpToSource}
                        />
                      </EvidenceDetails>
                    )}
                  </>
                ) : (
                  <>
                    <h4>{copy.facts}</h4>
                    {match.facts.length > 0 ? (
                      <LookupFactList
                        copy={copy}
                        facts={match.facts}
                        onJumpToSource={onJumpToSource}
                      />
                    ) : (
                      <p>{copy.noFacts}</p>
                    )}
                  </>
                )}
                {match.relationships.length > 0 && (
                  <>
                    <h4>{copy.relationships}</h4>
                    <ul>
                      {match.relationships.map((relationship) => (
                        <li key={relationship.id}>
                          {relationship.entity_a.canonical_name}{" "}
                          {relationship.label}{" "}
                          {relationship.entity_b.canonical_name} (
                          {positionText(copy, relationship, relationship.position)})
                        </li>
                      ))}
                    </ul>
                  </>
                )}
                {entityLinks && (
                  <EntryLinks
                    copy={copy}
                    entry={{ ...match.entity, members: match.members }}
                    candidates={mergeCandidates(
                      { ...match.entity, members: match.members },
                      lookupEntityOptions,
                    )}
                    state={entityLinks}
                    headingLevel={4}
                  />
                )}
              </article>
            );
          })}
        </div>
      )}
    </div>
  );
}

function WholeBookLookupSwitch({
  copy,
  wholeBook,
}: {
  copy: Copy;
  wholeBook: WholeBookLookupState;
}) {
  return (
    <div className="whole-book-lookup">
      <FormControlLabel
        control={
          <Switch
            checked={wholeBook.enabled}
            disabled={wholeBook.saving}
            onChange={(_, checked) => wholeBook.setEnabled(checked)}
            inputProps={{ "aria-describedby": "whole-book-lookup-help" }}
          />
        }
        label={copy.wholeBookLookup}
      />
      <FormHelperText id="whole-book-lookup-help">
        {copy.wholeBookLookupHelp}
      </FormHelperText>
      {wholeBook.error && (
        <ErrorNotice
          copy={copy}
          message={wholeBook.error}
          onDismiss={wholeBook.dismissError}
        />
      )}
    </div>
  );
}

function LookupFactList({
  copy,
  facts,
  onJumpToSource,
}: {
  copy: Copy;
  facts: LookupFact[];
  onJumpToSource: (chapterId: string, position: number) => void;
}) {
  return (
    <ul className="fact-list">
      {facts.map((fact) => (
        <li key={fact.id}>
          <p>{fact.text}</p>
          <p className="fact-metadata">
            {copy.factKinds[fact.kind]} · {copy.chapterLabel}{" "}
            {fact.chapter_title || fact.chapter_index + 1} ·{" "}
            {positionText(copy, fact, fact.position)}
          </p>
          <details className="source-excerpt">
            <summary>{copy.source}</summary>
            <blockquote>{fact.source_excerpt}</blockquote>
            {!isFromEarlierVolume(fact) && (
              <Button
                size="small"
                variant="outlined"
                onClick={() => onJumpToSource(fact.chapter_id, fact.position)}
              >
                {copy.jumpToSource}
              </Button>
            )}
          </details>
        </li>
      ))}
    </ul>
  );
}
