import { describe, expect, it } from "vitest";

import { visibleAliases } from "./aliasDisplay";

function shown(canonicalName: string, alias: string): boolean {
  return visibleAliases(canonicalName, [{ alias }]).length === 1;
}

describe("visible aliases", () => {
  it.each([
    ["Harry Potter", "Mr Potter"],
    ["Harry Potter", "Mr H. Potter"],
    ["Harry Potter", "Mr Harry Potter"],
    ["Harry Potter", "Mr. Potter"],
    ["Harry Potter", "H. Potter"],
    ["Karl Müller", "Herr Müller"],
    ["Greta Holm", "Frau Holm"],
  ])("hides %s's form of address or initial %s", (canonicalName, alias) => {
    expect(shown(canonicalName, alias)).toBe(false);
  });

  it.each([
    ["Albus Dumbledore", "Professor Dumbledore"],
    ["Mr Dursley", "Onkel Vernon"],
    ["Mr Dursley", "Mr Vernon Dursley"],
    ["Dudley", "Dudley Dursley"],
    ["Harry Potter", "Potter"],
    ["Harry Potter", "J. Potter"],
    ["Harry Potter", "Mr Weasley"],
  ])("keeps %s's alias %s, which adds a name", (canonicalName, alias) => {
    expect(shown(canonicalName, alias)).toBe(true);
  });

  it("keeps the order and fields of the remaining aliases", () => {
    const aliases = [
      { alias: "Mr Potter", first_position: 1 },
      { alias: "der Junge, der überlebte", first_position: 2 },
    ];

    expect(visibleAliases("Harry Potter", aliases)).toEqual([aliases[1]]);
  });
});
