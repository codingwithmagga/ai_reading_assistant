import type {
  AutomaticBackup,
  AutomaticBackupErrorCode,
  Book,
  Series,
  SkippedBackupBooks,
  UploadedBook,
  ExtractionJob,
  Chapter,
  ExtractionCoverageChapter,
  ChapterContent,
  Paragraph,
  RichTextSegment,
  ReadingProgress,
  EntityType,
  FactKind,
  EntityAlias,
  VolumeLabel,
  EntityListItem,
  LookupEntitySummary,
  Summary,
  LookupFact,
  NoteImage,
  LookupRelationship,
  EntityLookupMatch,
  EntityLookupResponse,
  RecapEvent,
  RecapResponse,
  ChapterOverviewFact,
  ChapterOverviewChapter,
  ChapterOverviewResponse,
  NotesExportChapter,
  NotesExportEntity,
  NotesExportResponse,
  EntityLink,
  MergeSuggestion,
} from "../apiTypes";
import { isBookSubject } from "./bookKinds";
import { isEntityTypeValue, isFactKindValue } from "./entityKinds";

export interface ApiErrorDetail {
  code?: string;
  message?: string;
  bookTitle?: string;
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
function isString(value: unknown): value is string {
  return typeof value === "string";
}
function isOptionalBoolean(value: unknown): boolean {
  return value === undefined || typeof value === "boolean";
}
function isRichTextSegment(value: unknown): value is RichTextSegment {
  return isRecord(value) && isString(value.text) &&
    isOptionalBoolean(value.bold) &&
    isOptionalBoolean(value.italic) &&
    isOptionalBoolean(value.underline) &&
    isOptionalBoolean(value.strike) &&
    isOptionalBoolean(value.code) &&
    isOptionalBoolean(value.sub) &&
    isOptionalBoolean(value.sup) &&
    isOptionalCount(value.row) &&
    isOptionalCount(value.column) &&
    isOptionalBoolean(value.header) &&
    isOptionalCount(value.colspan) &&
    isOptionalCount(value.rowspan) &&
    (value.image_id === undefined || isNullableString(value.image_id)) &&
    isOptionalCount(value.width) &&
    isOptionalCount(value.height) &&
    isOptionalBoolean(value.caption);
}
function isOptionalCount(value: unknown): boolean {
  return value === undefined || isNullableNonNegativeInteger(value);
}
function isNullableString(value: unknown): value is string | null {
  return value === null || isString(value);
}
function isNonNegativeInteger(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0;
}
function isNullableNonNegativeInteger(value: unknown): value is number | null {
  return value === null || isNonNegativeInteger(value);
}
export function isArrayOf<T>(
  value: unknown,
  isItem: (item: unknown) => item is T,
): value is T[] {
  return Array.isArray(value) && value.every(isItem);
}

function isBookKindWithSubject(kind: unknown, subject: unknown): boolean {
  if (kind === "fiction") {
    return subject === null;
  }
  return kind === "nonfiction" && isBookSubject(subject);
}

export function isBook(value: unknown): value is Book & Record<string, unknown> {
  return isRecord(value) && isString(value.id) && isString(value.title) &&
    isNullableString(value.author) && isNullableString(value.language) &&
    isString(value.created_at) && isString(value.status) &&
    isNullableString(value.series_id) && isNullableString(value.series_name) &&
    (value.series_volume === null ||
      (isNonNegativeInteger(value.series_volume) && value.series_volume >= 1)) &&
    isBookKindWithSubject(value.kind, value.subject) &&
    (value.whole_book_lookup === false ||
      (value.whole_book_lookup === true && value.kind === "nonfiction")) &&
    isString(value.source_hash);
}
export function isSeries(value: unknown): value is Series {
  return isRecord(value) && isString(value.id) && isString(value.name) &&
    isString(value.created_at);
}
export function isUploadedBook(value: unknown): value is UploadedBook {
  return isBook(value) &&
    typeof value.reused === "boolean" && isNullableString(value.error);
}
export function isExtractionJob(value: unknown): value is ExtractionJob {
  return isRecord(value) && isString(value.id) && isString(value.book_id) &&
    isString(value.type) &&
    (value.status === "pending" || value.status === "running" ||
      value.status === "completed" || value.status === "error") &&
    isNonNegativeInteger(value.progress) && value.progress <= 100 &&
    isNonNegativeInteger(value.min_chapter_index) &&
    (value.max_chapter_index === null || isNonNegativeInteger(value.max_chapter_index)) &&
    isNullableNonNegativeInteger(value.last_completed_chapter_index) &&
    isNullableNonNegativeInteger(value.last_completed_block_index) &&
    isNullableString(value.error_code) && isNullableString(value.error) &&
    isNonNegativeInteger(value.input_tokens) &&
    isNonNegativeInteger(value.output_tokens) &&
    (value.lease_expires_at === null || isString(value.lease_expires_at)) &&
    typeof value.paused === "boolean" &&
    (value.resume_at === null ||
      (isString(value.resume_at) && !Number.isNaN(Date.parse(value.resume_at)))) &&
    (value.stop_request === null || value.stop_request === "pause" ||
      value.stop_request === "cancel_keep" || value.stop_request === "cancel_discard") &&
    isNonNegativeInteger(value.skipped_blocks) &&
    isNonNegativeInteger(value.blocks_without_facts) &&
    isNonNegativeInteger(value.dropped_items) &&
    isNonNegativeInteger(value.skipped_summaries) &&
    isString(value.created_at);
}
export function isExtractionCoverageChapter(value: unknown): value is ExtractionCoverageChapter {
  return isRecord(value) && isNonNegativeInteger(value.chapter_index) &&
    isNullableString(value.chapter_title) &&
    isNonNegativeInteger(value.paragraph_count) && value.paragraph_count > 0 &&
    isNonNegativeInteger(value.extracted_paragraph_count) &&
    value.extracted_paragraph_count <= value.paragraph_count;
}
export function isChapter(value: unknown): value is Chapter & Record<string, unknown> {
  return isRecord(value) && isString(value.id) && isString(value.book_id) &&
    isNonNegativeInteger(value.index) && isNullableString(value.title) &&
    isNonNegativeInteger(value.start_position) &&
    isNonNegativeInteger(value.end_position) &&
    value.start_position <= value.end_position;
}
export function isParagraph(value: unknown): value is Paragraph {
  return isRecord(value) && isString(value.id) && isString(value.chapter_id) &&
    isNonNegativeInteger(value.position) && isString(value.text) &&
    (value.rich_text === undefined || value.rich_text === null ||
      (Array.isArray(value.rich_text) &&
        value.rich_text.every(isRichTextSegment)));
}
export function isChapterContent(value: unknown): value is ChapterContent {
  return isChapter(value) && isArrayOf(value.paragraphs, isParagraph) &&
    value.paragraphs.every((paragraph) =>
      paragraph.chapter_id === value.id &&
      paragraph.position >= value.start_position &&
      paragraph.position <= value.end_position);
}
export function isReadingProgress(value: unknown): value is ReadingProgress {
  return isRecord(value) && isString(value.book_id) &&
    (value.current_position === null || isNonNegativeInteger(value.current_position));
}
const isEntityType = isEntityTypeValue satisfies (value: unknown) => value is EntityType;
const isFactKind = isFactKindValue satisfies (value: unknown) => value is FactKind;
function hasValidVolumeLabel(value: Record<string, unknown>): value is VolumeLabel & Record<string, unknown> {
  const optional = <T>(field: unknown, check: (item: unknown) => item is T) =>
    field === undefined || field === null || check(field);
  const isVolumeNumber = (item: unknown): item is number =>
    typeof item === "number" && Number.isSafeInteger(item) && item >= 1;
  return optional(value.book_id, isString) &&
    optional(value.book_title, isString) &&
    optional(value.series_volume, isVolumeNumber);
}
function isEntityAlias(value: unknown): value is EntityAlias {
  return isRecord(value) && isString(value.alias) &&
    isNonNegativeInteger(value.first_position) && hasValidVolumeLabel(value);
}
function isSummary(value: unknown): value is Summary {
  return isRecord(value) && isString(value.text) &&
    isNonNegativeInteger(value.position) && isString(value.chapter_id) &&
    isNonNegativeInteger(value.chapter_index) &&
    isNullableString(value.chapter_title) && hasValidVolumeLabel(value) &&
    (value.images === undefined || isArrayOf(value.images, isNoteImage));
}
export function isEntityListItem(value: unknown): value is EntityListItem {
  return isRecord(value) && isString(value.id) && isEntityType(value.type) &&
    isString(value.canonical_name) &&
    isNonNegativeInteger(value.first_position) && hasValidVolumeLabel(value) &&
    isArrayOf(value.aliases, isEntityAlias) &&
    isArrayOf(value.summaries, isSummary) &&
    hasValidMembers(value) && hasValidMinorFlag(value);
}
function hasValidMinorFlag(value: Record<string, unknown>): boolean {
  return value.minor === undefined || typeof value.minor === "boolean";
}
function hasValidMembers(value: Record<string, unknown>): boolean {
  return value.members === undefined || isArrayOf(value.members, isLookupEntitySummary);
}
function isLookupEntitySummary(value: unknown): value is LookupEntitySummary {
  return isRecord(value) && isString(value.id) && isEntityType(value.type) &&
    isString(value.canonical_name) && isNonNegativeInteger(value.first_position) &&
    hasValidVolumeLabel(value);
}
function isNoteImage(value: unknown): value is NoteImage {
  return isRecord(value) && isNonNegativeInteger(value.position) &&
    isArrayOf(value.segments, isRichTextSegment);
}
function hasValidImage(value: Record<string, unknown>): boolean {
  return value.image === undefined || value.image === null || isNoteImage(value.image);
}
function isLookupFact(value: unknown): value is LookupFact {
  return isRecord(value) && isString(value.id) && isString(value.text) &&
    isFactKind(value.kind) && isNonNegativeInteger(value.position) &&
    isString(value.chapter_id) && isNonNegativeInteger(value.chapter_index) &&
    isNullableString(value.chapter_title) && isString(value.source_excerpt) &&
    hasValidImage(value) && hasValidVolumeLabel(value);
}
function isLookupRelationship(value: unknown): value is LookupRelationship {
  return isRecord(value) && isString(value.id) &&
    isLookupEntitySummary(value.entity_a) && isLookupEntitySummary(value.entity_b) &&
    isString(value.label) && isNonNegativeInteger(value.position) &&
    hasValidVolumeLabel(value);
}
function isEntityLookupMatch(value: unknown): value is EntityLookupMatch {
  return isRecord(value) && isLookupEntitySummary(value.entity) &&
    hasValidMembers(value) &&
    isArrayOf(value.aliases, isEntityAlias) &&
    isArrayOf(value.summaries, isSummary) &&
    isArrayOf(value.facts, isLookupFact) &&
    isArrayOf(value.relationships, isLookupRelationship);
}
export function isEntityLookupResponse(value: unknown): value is EntityLookupResponse {
  return isRecord(value) && isString(value.query) &&
    isNonNegativeInteger(value.position) &&
    isArrayOf(value.matches, isEntityLookupMatch);
}
function isRecapEvent(value: unknown): value is RecapEvent {
  return isRecord(value) && isString(value.id) && isString(value.text) &&
    isNonNegativeInteger(value.position) && isString(value.chapter_id) &&
    isNonNegativeInteger(value.chapter_index) &&
    isNullableString(value.chapter_title) && isString(value.source_excerpt) &&
    isLookupEntitySummary(value.entity) && hasValidVolumeLabel(value);
}
export function isRecapResponse(value: unknown): value is RecapResponse {
  return isRecord(value) && isNonNegativeInteger(value.position) &&
    isArrayOf(value.story_summaries, isSummary) &&
    isArrayOf(value.chapter_summaries, isSummary) &&
    isArrayOf(value.events, isRecapEvent) &&
    isArrayOf(value.characters, isEntityListItem);
}
function isChapterOverviewFact(value: unknown): value is ChapterOverviewFact {
  return isRecord(value) && isString(value.id) && isString(value.text) &&
    isFactKind(value.kind) && isNonNegativeInteger(value.position) &&
    isString(value.source_excerpt) && isLookupEntitySummary(value.entity) &&
    hasValidImage(value) && hasValidVolumeLabel(value);
}
function isChapterOverviewChapter(value: unknown): value is ChapterOverviewChapter {
  return isRecord(value) && isString(value.id) &&
    isNonNegativeInteger(value.index) && isNullableString(value.title) &&
    isNonNegativeInteger(value.start_position) &&
    isNonNegativeInteger(value.end_position) &&
    value.start_position <= value.end_position && hasValidVolumeLabel(value) &&
    isNullableString(value.summary) && isArrayOf(value.key_points, isString) &&
    isArrayOf(value.facts, isChapterOverviewFact) &&
    isArrayOf(value.relationships, isLookupRelationship);
}
export function isChapterOverviewResponse(
  value: unknown,
): value is ChapterOverviewResponse {
  return isRecord(value) && isNonNegativeInteger(value.position) &&
    isArrayOf(value.chapters, isChapterOverviewChapter);
}
export function isNotesExportResponse(value: unknown): value is NotesExportResponse {
  function isNotesExportEntity(entity: unknown): entity is NotesExportEntity {
    return isRecord(entity) &&
      isLookupEntitySummary(entity) &&
      isArrayOf(entity.aliases, isEntityAlias) &&
      isArrayOf(entity.summaries, isSummary) &&
      isArrayOf(entity.facts, isLookupFact) &&
      hasValidMinorFlag(entity);
  }
  function isNotesExportChapter(chapter: unknown): chapter is NotesExportChapter {
    return isRecord(chapter) && isString(chapter.id) &&
      isNonNegativeInteger(chapter.index) && isNullableString(chapter.title) &&
      isString(chapter.summary) && isArrayOf(chapter.key_points, isString) &&
      hasValidVolumeLabel(chapter);
  }

  return isRecord(value) && isString(value.book_id) && isString(value.title) &&
    isNullableString(value.author) && isNullableString(value.language) &&
    isNonNegativeInteger(value.position) &&
    isArrayOf(value.story_summaries, isSummary) &&
    isArrayOf(value.chapters, isNotesExportChapter) &&
    isArrayOf(value.entities, isNotesExportEntity) &&
    isArrayOf(value.relationships, isLookupRelationship) &&
    isArrayOf(value.events, isRecapEvent);
}

const AUTOMATIC_BACKUP_ERRORS: readonly AutomaticBackupErrorCode[] = [
  "directory_missing",
  "not_writable",
  "no_space",
  "database_damaged",
  "unsupported_database",
  "failed",
];

function isNullableTimestamp(value: unknown): value is string | null {
  return value === null || (isString(value) && !Number.isNaN(Date.parse(value)));
}

export function isAutomaticBackup(value: unknown): value is AutomaticBackup {
  return isRecord(value) && typeof value.enabled === "boolean" &&
    isNonNegativeInteger(value.interval_hours) && isNonNegativeInteger(value.keep) &&
    isNullableTimestamp(value.last_success_at) &&
    (value.last_error === null ||
      AUTOMATIC_BACKUP_ERRORS.some((code) => code === value.last_error)) &&
    isNullableTimestamp(value.last_error_at);
}

export function isSkippedBackupBooks(value: unknown): value is SkippedBackupBooks {
  return isRecord(value) && isNonNegativeInteger(value.count) && value.count >= 1 &&
    isArrayOf(value.books, (item): item is SkippedBackupBooks["books"][number] =>
      isRecord(item) && isString(item.book_id) && isString(item.book_title) &&
      isString(item.code)) &&
    value.books.length <= value.count;
}

export function isMergeSuggestion(value: unknown): value is MergeSuggestion {
  return isRecord(value) &&
    isLookupEntitySummary(value.entity_a) && isLookupEntitySummary(value.entity_b);
}

export function isEntityLink(value: unknown): value is EntityLink {
  return isRecord(value) && isString(value.id) &&
    (value.kind === "merge" || value.kind === "split") &&
    isLookupEntitySummary(value.entity_a) && isLookupEntitySummary(value.entity_b) &&
    isNullableNonNegativeInteger(value.position);
}
