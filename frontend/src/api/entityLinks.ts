import type { EntityLink } from "../apiTypes";
import { isArrayOf, isEntityLink } from "./apiValidation";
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

/** Joins the entries of two entities of different volumes into one. */
export function mergeEntries(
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
      kind: "merge",
      entity_id: entityId,
      other_entity_id: otherEntityId,
      position,
    }),
  });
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
