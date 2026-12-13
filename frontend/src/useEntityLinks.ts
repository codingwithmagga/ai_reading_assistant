import { useEffect, useRef, useState } from "react";
import {
  EntityLink,
  deleteEntityLink,
  detachEntry,
  getEntityLinks,
  mergeEntries,
} from "./api";
import { Copy, getErrorMessage } from "./i18n";

interface UseEntityLinksOptions {
  bookId: string;
  position: number | null;
  /** Books of a series can also merge entries across volumes. */
  inSeries: boolean;
  copy: Copy;
  /** Called after a correction changed, so the notes are loaded again. */
  onChanged: () => void;
}

/** Loads the visible manual corrections of linked entries and changes them. */
export function useEntityLinks({
  bookId,
  position,
  inSeries,
  copy,
  onChanged,
}: UseEntityLinksOptions) {
  const [loaded, setLoaded] = useState<{ key: string; links: EntityLink[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [reload, setReload] = useState(0);
  const savingRef = useRef(false);
  const copyRef = useRef(copy);
  const key = position !== null ? `${bookId}:${position}` : null;

  useEffect(() => {
    copyRef.current = copy;
  }, [copy]);

  useEffect(() => {
    if (key === null || position === null) {
      return;
    }
    let active = true;
    getEntityLinks(bookId, position).then(
      (links) => {
        if (active) setLoaded({ key, links });
      },
      (requestError: unknown) => {
        if (active) {
          setError(
            `${copyRef.current.entityLinksLoadFailed} ${getErrorMessage(requestError, copyRef.current)}`,
          );
        }
      },
    );
    return () => {
      active = false;
    };
  }, [bookId, position, key, reload]);

  async function run(action: (position: number) => Promise<unknown>, failure: string) {
    if (position === null || savingRef.current) {
      return;
    }
    savingRef.current = true;
    setSaving(true);
    setError(null);
    try {
      await action(position);
      setReload((attempt) => attempt + 1);
      onChanged();
    } catch (requestError) {
      setError(`${failure} ${getErrorMessage(requestError, copy)}`);
    } finally {
      savingRef.current = false;
      setSaving(false);
    }
  }

  return {
    // Corrections of another position or book are never shown.
    links: loaded !== null && loaded.key === key ? loaded.links : [],
    inSeries,
    error,
    saving,
    dismissError: () => setError(null),
    merge: (entityId: string, otherEntityId: string) =>
      run(
        (at) => mergeEntries(bookId, entityId, otherEntityId, at),
        copy.entityMergeFailed,
      ),
    detach: (entityId: string) =>
      run((at) => detachEntry(bookId, entityId, at), copy.entityDetachFailed),
    undo: (linkId: string) =>
      run((at) => deleteEntityLink(bookId, linkId, at), copy.entityLinkUndoFailed),
  };
}

export type EntityLinksState = ReturnType<typeof useEntityLinks>;
