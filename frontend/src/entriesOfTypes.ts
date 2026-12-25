import { ChapterOverviewResponse, EntityListItem, EntityType } from "./api";

/** Entries of the given types, including those only a fact of the overview names. */
export function entriesOfTypes(
  types: readonly EntityType[],
  entities: EntityListItem[],
  overview: ChapterOverviewResponse | null,
): EntityListItem[] {
  const entries = new Map(
    entities
      .filter((entity) => types.includes(entity.type))
      .map((entity) => [entity.id, entity]),
  );
  for (const chapter of overview?.chapters ?? []) {
    for (const { entity } of chapter.facts) {
      if (types.includes(entity.type) && !entries.has(entity.id)) {
        entries.set(entity.id, {
          id: entity.id,
          type: entity.type,
          canonical_name: entity.canonical_name,
          first_position: entity.first_position,
          aliases: [],
          summaries: [],
        });
      }
    }
  }
  return Array.from(entries.values());
}
