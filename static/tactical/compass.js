// Screen coordinates. Keep the wire value (including signs, named codes,
// or shot counts) separate from the direction shown to the player.
const headings = [
  ["左上", "↖", "up_left", "西北", "nw"], ["上", "↑", "up", "北", "north"], ["右上", "↗", "up_right", "东北", "ne"],
  ["左", "←", "left", "西", "west"], null, ["右", "→", "right", "东", "east"],
  ["左下", "↙", "down_left", "西南", "sw"], ["下", "↓", "down", "南", "south"], ["右下", "↘", "down_right", "东南", "se"],
];

export const compass = headings.map((names, index) => names && ({
  name: names[0], arrow: names[1], dx: index % 3 - 1, dy: Math.floor(index / 3) - 1, index,
}));

export function vectorHeading(dx, dy) {
  return compass.find(d => d && d.dx === Number(dx) && d.dy === Number(dy)) || null;
}

function parseHeading(text) {
  const pair = /^([+-]?[01])\s*[,，]\s*([+-]?[01])$/.exec(text);
  if (pair) return vectorHeading(pair[1], pair[2]);
  const name = text.replace(/^向/, "");
  return compass[headings.findIndex(names => names?.includes(name))] || null;
}

export function choiceHeading(entry) {
  if (entry.dx != null && entry.dy != null) return vectorHeading(entry.dx, entry.dy);
  const label = String(entry.label || "").trim();
  const shots = /^方向\s*([+-]?[01],[+-]?[01])，\s*(\d+)\s*发$/.exec(label);
  if (shots) {
    const heading = parseHeading(shots[1]);
    return heading && {...heading, shots: shots[2]};
  }
  const code = String(entry.code || "");
  const tagged = /^(方向|[+-])/.test(label);
  // Generic options also carry board coordinates and numeric allocations.
  // Only accept a signed/labelled direction or a named direction code.
  if (!tagged && !/^[a-z_]+$/.test(code)) return null;
  const heading = parseHeading(label.replace(/^方向\s*/, ""));
  return heading && (tagged || heading === parseHeading(code)) ? heading : null;
}

export function promptHeading(prompt, option) {
  if (prompt.kind === "required_direction") return parseHeading(String(option).trim());
  const label = prompt.choice_context?.option_labels?.[option];
  if (prompt.kind !== "required_option_selection" || prompt.choice_context?.board_cells
      || !label?.startsWith("方向")) return null;
  return parseHeading(label.replace(/^方向\s*/, ""));
}
