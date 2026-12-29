import type { EntityLink, EntityLinkKind, MergeSuggestion } from "../apiTypes";
import { isArrayOf, isEntityLink, isMergeSuggestion } from "./apiValidation";
import { requestJson, responseError, validateReadingPosition } from "./apiRequest";

const JSON_HEADERS = { "Content-Type": "application/json" };

function linksPath(bookId: string): string {
  return `/books/${encodeURIComponent(bookId)}/entity-links`;
}

function isEntityLinks(value: unknown): value is EntityLink[] {
  return isArrayOf(value, isEntityLink);
}

export function getEntityLinks(bookId: string, position: number): Promise<EntityLink[]> {
  validateReadingPosition(position);
  const params = new URLSearchParams({ position: String(position) });
  return requestJson(`${linksPath(bookId)}?${params.toString()}`, isEntityLinks);
}

function isMergeSuggestions(value: unknown): value is MergeSuggestion[] {
  return isArrayOf(value, isMergeSuggestion);
}

export function getMergeSuggestions(
  bookId: string,
  position: number,
): Promise<MergeSuggestion[]> {
  validateReadingPosition(position);
  const params = new URLSearchParams({ position: String(position) });
  return requestJson(
    `/books/${encodeURIComponent(bookId)}/entity-merge-suggestions?${params.toString()}`,
    isMergeSuggestions,
  );
}

function correctPair(
  kind: EntityLinkKind,
  bookId: string,
  entityId: string,
  otherEntityId: string,
  position: number,
): Promise<EntityLink[]> {
  validateReadingPosition(position);
  return requestJson(linksPath(bookId), isEntityLinks, {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({
      kind,
      entity_id: entityId,
      other_entity_id: otherEntityId,
      position,
    }),
  });
}

/** Joins the entries of two entities: of different volumes, or a suggested pair. */
export function mergeEntries(
  bookId: string,
  entityId: string,
  otherEntityId: string,
  position: number,
): Promise<EntityLink[]> {
  return correctPair("merge", bookId, entityId, otherEntityId, position);
}

/** Rejects a suggested merge: the two entries stay apart. */
export function keepEntriesApart(
  bookId: string,
  entityId: string,
  otherEntityId: string,
  position: number,
): Promise<EntityLink[]> {
  return correctPair("split", bookId, entityId, otherEntityId, position);
}

/** Keeps an entity apart from every other entity of its linked entry. */
export function detachEntry(
  bookId: string,
  entityId: string,
  position: number,
): Promise<EntityLink[]> {
  validateReadingPosition(position);
  return requestJson(linksPath(bookId), isEntityLinks, {
    method: "POST",
    headers: JSON_HEADERS,
    body: JSON.stringify({ kind: "split", entity_id: entityId, position }),
  });
}

export async function deleteEntityLink(
  bookId: string,
  linkId: string,
  position: number,
): Promise<void> {
  validateReadingPosition(position);
  const params = new URLSearchParams({ position: String(position) });
  const response = await fetch(
    `/api${linksPath(bookId)}/${encodeURIComponent(linkId)}?${params.toString()}`,
    { method: "DELETE" },
  );
  if (!response.ok) {
    let payload: unknown;
    try {
      payload = await response.json();
    } catch {
      throw responseError(undefined, response.status);
    }
    throw responseError(payload, response.status);
  }
}
