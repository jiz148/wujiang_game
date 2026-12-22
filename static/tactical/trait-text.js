import { state } from '../core/state.js';

// Card positions are stable. A single selectable component may cover
// multiple (even non-adjacent) rows, or no component may own a printed row.
export function traitReadout(unit, raw = unit.raw_trait_text) {
  const text = raw?.trim() || "";
  const original = text === "无" ? "" : text;
  if (Array.isArray(unit.trait_sources)) {
    const rows = [];
    unit.trait_sources.forEach((source, index) => {
      if (!source) return; // a removed trait leaves its original number vacant
      const number = index + 1;
      const trait = unit.traits?.find(t => t.trait_number === number || t.trait_numbers?.includes(number));
      rows.push({trait, number, label:"特性" + number, source, description:trait?.description || ""});
    });
    return {original, rows};
  }
  return {original, rows:legacyRows(unit, original)};
}

// Older replays and short previews may have only card text. Split at card
// boundaries, keeping explanations such as （一回合一次；瞬移…） intact.
function sourceParts(text) {
  const parts = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (ch === "（" || ch === "(") depth++;
    if (ch === "）" || ch === ")") depth = Math.max(0, depth - 1);
    if (!depth && (ch === "；" || ch === ";")) {
      parts.push(text.slice(start, i).trim());
      start = i + 1;
    }
  }
  parts.push(text.slice(start).trim());
  return parts.filter(Boolean);
}

function legacyRows(unit, original) {
  const makeRow = (source, number, trait) => ({
    number, label:"特性" + number, source, trait, description:trait?.description?.trim() || "",
  });
  const printed = sourceParts(original).map((source, i) => makeRow(source, i + 1));
  const extra = [];
  for (const trait of unit.traits || []) {
    const source = trait.source_text?.trim() || trait.source_fragment?.trim() || "";
    let bound = false;
    // Use a keyword as a match only when it is actually on this card.
    for (const part of source ? sourceParts(source) : [trait.name]) {
      const row = printed.find(r => !r.trait && r.source === part);
      if (row) {
        row.trait = trait;
        bound = true;
      }
    }
    if (!bound) extra.push(makeRow(source, printed.length + extra.length + 1, trait));
  }
  // Never restore a missing live trait from the original catalog. Keep the
  // numbers assigned before filtering, including gaps left by 豪夺 or 净化.
  const card = original && unit.traits && unit.hero_code &&
    state.heroes?.find(h => h.code === unit.hero_code && h.raw_trait_text === original);
  const known = new Set(card?.trait_sources?.flatMap(sourceParts));
  return printed.filter(row => row.trait || !known.has(row.source)).concat(extra);
}

export function traitLines(unit) {
  const {rows} = traitReadout(unit);
  return rows.length ? rows.map(row => [row.label, row.source || row.description || "暂无原文"]) : [["特性", "无"]];
}
