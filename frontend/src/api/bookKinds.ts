/** The subjects a non-fiction book can have; the backend and the UI copy list the same ones. */
export const BOOK_SUBJECTS = ["programming", "finance", "parenting"] as const;

export function isBookSubject(value: unknown): value is (typeof BOOK_SUBJECTS)[number] {
  return BOOK_SUBJECTS.some((subject) => subject === value);
}
