// Forms of address that add nothing to a name; titles such as "Professor" are kept.
const FORMS_OF_ADDRESS = new Set(["mr", "mrs", "ms", "miss", "herr", "frau", "fräulein"]);

function words(name: string): string[] {
  return name
    .toLocaleLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word.replace(/\.$/, ""));
}

/**
 * True when the alias is the canonical name with a form of address or an initial,
 * such as "Mr Potter" or "H. Potter" for "Harry Potter".
 */
function isFormOfAddressVariant(canonicalName: string, alias: string): boolean {
  const nameWords = words(canonicalName);
  let shortened = false;
  for (const word of words(alias)) {
    if (FORMS_OF_ADDRESS.has(word)) {
      shortened = true;
    } else if ([...word].length === 1 && nameWords.some((name) => name.startsWith(word))) {
      shortened = true;
    } else if (!nameWords.includes(word)) {
      return false;
    }
  }
  return shortened;
}

/** The aliases worth showing next to a name; search still uses all of them. */
export function visibleAliases<T extends { alias: string }>(
  canonicalName: string,
  aliases: T[],
): T[] {
  return aliases.filter((alias) => !isFormOfAddressVariant(canonicalName, alias.alias));
}
