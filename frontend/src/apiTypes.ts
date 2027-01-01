import type { BOOK_SUBJECTS } from "./api/bookKinds";
import type { ENTITY_TYPES, FACT_KINDS } from "./api/entityKinds";

export type BookKind = "fiction" | "nonfiction";
export type BookSubject = (typeof BOOK_SUBJECTS)[number];

/** A novel has no subject; a non-fiction book always has one. */
export type BookKindChoice =
  | { kind: "fiction"; subject: null }
  | { kind: "nonfiction"; subject: BookSubject };

export interface Book {
  id: string;
  title: string;
  author: string | null;
  language: string | null;
  created_at: string;
  status: string;
  series_id: string | null;
  series_name: string | null;
  series_volume: number | null;
  kind: BookKind;
  subject: BookSubject | null;
  /** Notes cover the whole book instead of following the position; never for a novel. */
  whole_book_lookup: boolean;
  /** SHA-256 of the uploaded EPUB file. */
  source_hash: string;
}

export interface Series {
  id: string;
  name: string;
  created_at: string;
}

export interface UploadedBook extends Book {
  reused: boolean;
  error: string | null;
}

export type ExtractionJobStatus = "pending" | "running" | "completed" | "error";

/** Asks the worker of a running job to stop after its current block. */
export type ExtractionStopRequest = "pause" | "cancel_keep" | "cancel_discard";

export interface ExtractionJob {
  id: string;
  book_id: string;
  type: string;
  status: ExtractionJobStatus;
  progress: number;
  min_chapter_index: number;
  max_chapter_index: number | null;
  last_completed_chapter_index: number | null;
  last_completed_block_index: number | null;
  error_code: string | null;
  error: string | null;
  input_tokens: number;
  output_tokens: number;
  lease_expires_at: string | null;
  /** A paused job stays "pending" but is skipped by the queue. */
  paused: boolean;
  /** When a job that hit the AI provider's usage limit continues by itself. */
  resume_at: string | null;
  stop_request: ExtractionStopRequest | null;
  /** Text blocks whose model answer stayed invalid; they produced no notes. */
  skipped_blocks: number;
  /** Long text blocks whose valid answers left no fact in the notes. */
  blocks_without_facts: number;
  /** Items of model answers that could not be stored. */
  dropped_items: number;
  /** Chapters of the book whose summary answer stayed invalid; counted for the whole book. */
  skipped_summaries: number;
  created_at: string;
}

/** How much of a chapter all extractions of the book have processed so far. */
export interface ExtractionCoverageChapter {
  chapter_index: number;
  chapter_title: string | null;
  paragraph_count: number;
  extracted_paragraph_count: number;
}

export interface Chapter {
  id: string;
  book_id: string;
  index: number;
  title: string | null;
  start_position: number;
  end_position: number;
}

export interface Paragraph {
  id: string;
  chapter_id: string;
  position: number;
  text: string;
  rich_text?: RichTextSegment[] | null;
}

export interface RichTextSegment {
  text: string;
  bold?: boolean;
  italic?: boolean;
  underline?: boolean;
  strike?: boolean;
  code?: boolean;
  sub?: boolean;
  sup?: boolean;
  /** Set on every segment of a table: its cell, counted within its row. */
  row?: number | null;
  column?: number | null;
  header?: boolean;
  colspan?: number;
  rowspan?: number;
  /** Set on an image, whose text is its alt text; the size is known for most images. */
  image_id?: string | null;
  width?: number | null;
  height?: number | null;
  /** The text belongs to the caption below the images of its paragraph. */
  caption?: boolean;
}

export interface ChapterContent extends Chapter {
  paragraphs: Paragraph[];
}

/** Books a backup left out because their data could not be restored safely. */
export interface SkippedBackupBooks {
  /** All skipped books; `books` lists only the first ones. */
  count: number;
  books: { book_id: string; book_title: string; code: string }[];
}

export type AutomaticBackupErrorCode =
  | "directory_missing"
  | "not_writable"
  | "no_space"
  | "database_damaged"
  | "unsupported_database"
  | "failed";

/** The backups the server writes on its own; an error stays until a later one succeeds. */
export interface AutomaticBackup {
  enabled: boolean;
  interval_hours: number;
  keep: number;
  last_success_at: string | null;
  last_error: AutomaticBackupErrorCode | null;
  last_error_at: string | null;
}

export interface BackupDownload {
  blob: Blob;
  skippedBooks: SkippedBackupBooks | null;
}

export interface ReadingProgress {
  book_id: string;
  current_position: number | null;
}

export type EntityType = (typeof ENTITY_TYPES)[number];
export type FactKind = (typeof FACT_KINDS)[number];

/** Names the earlier volume an entry comes from; empty for the current book. */
export interface VolumeLabel {
  book_id?: string | null;
  book_title?: string | null;
  series_volume?: number | null;
}

export interface EntityAlias extends VolumeLabel {
  alias: string;
  first_position: number;
}

/** The images of one paragraph a note points to, followed by their caption. */
export interface NoteImage {
  position: number;
  segments: RichTextSegment[];
}

export interface BookImageFile {
  extension: string;
  content: Uint8Array;
}

/** A running summary as known at the end of its chapter. */
export interface Summary extends VolumeLabel {
  text: string;
  position: number;
  chapter_id: string;
  chapter_index: number;
  chapter_title: string | null;
  /** The images whose places `[[Bild:<position>]]` marks in the text. */
  images?: NoteImage[];
}

export interface EntityListItem extends VolumeLabel {
  id: string;
  type: EntityType;
  canonical_name: string;
  first_position: number;
  aliases: EntityAlias[];
  /** Latest visible summary of each linked entry, earlier volumes first. */
  summaries: Summary[];
  /** Every linked entity, earlier volumes first; a single entity is its own member. */
  members?: LookupEntitySummary[];
  /** The visible notes say little about this place or object; lists set it aside. */
  minor?: boolean;
}

export interface LookupEntitySummary extends VolumeLabel {
  id: string;
  type: EntityType;
  canonical_name: string;
  first_position: number;
}

export interface LookupFact extends VolumeLabel {
  id: string;
  text: string;
  kind: FactKind;
  position: number;
  chapter_id: string;
  chapter_index: number;
  chapter_title: string | null;
  source_excerpt: string;
  /** Missing until the reading position has reached the image. */
  image?: NoteImage | null;
}

export interface LookupRelationship extends VolumeLabel {
  id: string;
  entity_a: LookupEntitySummary;
  entity_b: LookupEntitySummary;
  label: string;
  position: number;
}

export interface EntityLookupMatch {
  entity: LookupEntitySummary;
  members?: LookupEntitySummary[];
  aliases: EntityAlias[];
  summaries: Summary[];
  facts: LookupFact[];
  relationships: LookupRelationship[];
}

export interface EntityLookupResponse {
  query: string;
  position: number;
  matches: EntityLookupMatch[];
}

export interface RecapEvent extends VolumeLabel {
  id: string;
  text: string;
  position: number;
  chapter_id: string;
  chapter_index: number;
  chapter_title: string | null;
  source_excerpt: string;
  entity: LookupEntitySummary;
}

export interface RecapResponse {
  position: number;
  /** Latest visible story summary of each volume, earlier volumes first. */
  story_summaries: Summary[];
  /** Summary of each completed chapter of the current book, in reading order. */
  chapter_summaries: Summary[];
  events: RecapEvent[];
  characters: EntityListItem[];
}

export interface ChapterOverviewFact extends VolumeLabel {
  id: string;
  text: string;
  kind: FactKind;
  position: number;
  source_excerpt: string;
  entity: LookupEntitySummary;
  /** Missing until the reading position has reached the image. */
  image?: NoteImage | null;
}

export interface ChapterOverviewChapter extends VolumeLabel {
  id: string;
  index: number;
  title: string | null;
  start_position: number;
  end_position: number;
  /** The chapter's own summary once its last paragraph is read, otherwise null. */
  summary: string | null;
  /** Key takeaways of a non-fiction chapter, visible together with its summary. */
  key_points: string[];
  facts: ChapterOverviewFact[];
  relationships: LookupRelationship[];
}

export interface ChapterOverviewResponse {
  position: number;
  chapters: ChapterOverviewChapter[];
}

export interface NotesExportEntity extends LookupEntitySummary {
  aliases: EntityAlias[];
  /** Latest visible summary of each linked entry, earlier volumes first. */
  summaries: Summary[];
  facts: LookupFact[];
  /** As in `EntityListItem`. */
  minor?: boolean;
}

/** A completely read chapter that has a summary. */
export interface NotesExportChapter extends VolumeLabel {
  id: string;
  index: number;
  title: string | null;
  summary: string;
  key_points: string[];
}

export interface NotesExportResponse {
  book_id: string;
  title: string;
  author: string | null;
  language: string | null;
  position: number;
  /** Latest visible story summary of each volume, earlier volumes first. */
  story_summaries: Summary[];
  /** Earlier volumes first, each in reading order. */
  chapters: NotesExportChapter[];
  entities: NotesExportEntity[];
  relationships: LookupRelationship[];
  events: RecapEvent[];
}

export type EntityLinkKind = "merge" | "split";

/** A manual correction of linked entries; both entities are visible at the position. */
export interface EntityLink {
  id: string;
  kind: EntityLinkKind;
  entity_a: LookupEntitySummary;
  entity_b: LookupEntitySummary;
  /** Set for a merge within one book; it applies from here on. */
  position: number | null;
}

/** Two entries that may be the same; the user decides. */
export interface MergeSuggestion {
  entity_a: LookupEntitySummary;
  entity_b: LookupEntitySummary;
}
