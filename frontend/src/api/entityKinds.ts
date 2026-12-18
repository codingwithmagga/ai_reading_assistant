/**
 * The entity types and fact kinds of the notes; the backend lists the same ones. Novels use
 * person, place, group, object, concept and description, relationship, event, motivation;
 * non-fiction uses person, group, place, term, tool, work and definition, description,
 * example, claim, relationship, event.
 */
export const ENTITY_TYPES = [
  "person",
  "place",
  "group",
  "object",
  "concept",
  "term",
  "tool",
  "work",
] as const;

export const FACT_KINDS = [
  "description",
  "relationship",
  "event",
  "motivation",
  "definition",
  "example",
  "claim",
] as const;

export function isEntityTypeValue(value: unknown): value is (typeof ENTITY_TYPES)[number] {
  return ENTITY_TYPES.some((type) => type === value);
}

export function isFactKindValue(value: unknown): value is (typeof FACT_KINDS)[number] {
  return FACT_KINDS.some((kind) => kind === value);
}
