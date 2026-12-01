import { useState } from "react";

export interface ExpandedSections {
  isExpanded: (id: string, initiallyExpanded: boolean) => boolean;
  setExpanded: (id: string, expanded: boolean) => void;
}

/**
 * Remembers which blocks the user opened or closed. Held above the views,
 * which unmount when another one is shown.
 */
export function useExpandedSections(): ExpandedSections {
  const [chosen, setChosen] = useState<Record<string, boolean>>({});
  return {
    isExpanded: (id, initiallyExpanded) => chosen[id] ?? initiallyExpanded,
    setExpanded: (id, expanded) =>
      setChosen((current) => ({ ...current, [id]: expanded })),
  };
}
