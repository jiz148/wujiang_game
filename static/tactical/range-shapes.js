const key = ({ x, y }) => `${x},${y}`;

// Only complete, explicitly sized footprints are interchangeable with a
// rectangle drag. A direction, a growth strip or a coordinate is not one.
export function rectangleOptions(selection) {
  if (selection?.mode !== "option" || selection.requires_unit || !selection.cells_by_option) return null;
  const byCell = new Map();
  const byArea = new Map();
  for (const {code, disabled} of selection.options || []) {
    if (disabled) continue;
    const cells = selection.cells_by_option[code];
    const match = /^(\d+)x(\d+)@(\d+),(\d+)$/.exec(code);
    if (!match || !cells?.length) return null;
    const [, width, height, left, top] = match.map(Number);
    if (width * height !== cells.length || new Set(cells.map(key)).size !== cells.length ||
        cells.some(p => p.x < left || p.x >= left + width || p.y < top || p.y >= top + height)) return null;
    byArea.set(cells, {code, width, height});
    for (const cell of cells) {
      const id = key(cell);
      if (!byCell.has(id)) byCell.set(id, []);
      byCell.get(id).push(cells);
    }
  }
  if (!byArea.size) return null;
  // Tap to cover the pointed square with the smallest available body.
  // Dragging two corners, instead, must never silently pick a different box.
  for (const choices of byCell.values()) choices.sort((a, b) => a.length - b.length);
  return {
    cellKeys: new Set(byCell.keys()),
    byArea,
    at: function (cell, dx, dy, start) {
      const choices = byCell.get(key(cell)) || [];
      if (!start || key(start) === key(cell)) return choices;
      const from = byCell.get(key(start));
      const area = (Math.abs(start.x - cell.x) + 1) * (Math.abs(start.y - cell.y) + 1);
      return choices.filter(cells => cells.length === area && from?.includes(cells));
    },
  };
}

// Input is one normalized, unordered server pattern. Breath attacks may
// omit the caster's own squares. Never put those squares back in the payload.
function shape(cells, actorCells) {
  if (!cells.length) return null;
  let left = Infinity;
  let top = Infinity;
  let right = -Infinity;
  let bottom = -Infinity;
  for (const { x, y } of cells) {
    left = Math.min(left, x);
    right = Math.max(right, x);
    top = Math.min(top, y);
    bottom = Math.max(bottom, y);
  }
  const width = right - left + 1;
  const height = bottom - top + 1;
  const gaps = width * height - cells.length;
  let line = width === 1 || height === 1;
  if (gaps) {
    const diagonal = width === height && width === cells.length && (
      cells.every(p => p.x - left === p.y - top) ||
      cells.every(p => p.x - left === bottom - p.y)
    );
    line = diagonal;
    if (!diagonal) {
      if (gaps > actorCells.length || width === 1 || height === 1) return null;
      const missing = actorCells.filter(p => p.x >= left && p.x <= right && p.y >= top && p.y <= bottom
        && !cells.some(c => c.x === p.x && c.y === p.y));
      if (missing.length !== gaps) return null;
    }
  }
  return { cells, x: (left + right) / 2, y: (top + bottom) / 2, line };
}

// Build once per selection. Pointer moves only rank candidates under the cursor.
export function rangeShapes(action, patterns, actorCells = [], coverage = null) {
  const selection = action?.preview?.selection;
  if (!patterns?.length || selection?.ordered || selection?.required_cells > 0
      || action?.kind === "move" || action?.preview?.pattern_destinations?.length
      || (action?.kind === "attack" && selection?.mode === "choice_pattern")) return null;

  const byCell = new Map();
  let largest = 0;
  let line = true;
  for (const cells of patterns) {
    const candidate = shape(cells, actorCells);
    if (!candidate) return null;
    line = line && candidate.line;
    largest = Math.max(largest, cells.length);
    for (const cell of cells) {
      const id = key(cell);
      if (!byCell.has(id)) byCell.set(id, new Set());
      byCell.get(id).add(candidate);
    }
  }
  if (largest < 2) return null;
  // In a tight space, every possible pair of free picks can look adjacent.
  const n = byCell.size;
  if (n > 2 && largest === 2 && patterns.length === n * (n - 1) / 2
      && patterns.every(cells => cells.length === 2)) return null;

  return {
    coverage,
    line,
    // Preserve the square under the pointer and the entire footprint. Never
    // fall back to a rotated, clipped or merely nearby shape on a bad drop.
    shifted: function (cells, start, end) {
      const hits = byCell.get(key(end));
      if (!hits) return null;
      const dx = end.x - start.x;
      const dy = end.y - start.y;
      const moved = new Set(cells.map(p => key({x:p.x + dx, y:p.y + dy})));
      for (const candidate of hits) {
        if (candidate.cells.length === moved.size && candidate.cells.every(p => moved.has(key(p)))) {
          return candidate.cells;
        }
      }
      return null;
    },
    at: function (cell, dx = 0, dy = 0, start = null) {
      const hits = byCell.get(key(cell));
      if (!hits) return [];
      const from = start && byCell.get(key(start));
      // Near the middle, don't let a one-pixel wobble pick friendly fire
      // over an equally close clear shot. A corner aim or drag always wins.
      const centered = coverage && !start && Math.max(Math.abs(dx), Math.abs(dy)) < .16;
      const x = cell.x + (centered ? 0 : dx);
      const y = cell.y + (centered ? 0 : dy);
      return Array.from(hits, candidate => ({
        cells: candidate.cells,
        anchored: from?.has(candidate) || false,
        distance: (candidate.x - x) ** 2 + (candidate.y - y) ** 2,
      })).sort((a, b) => b.anchored - a.anchored || a.distance - b.distance
        || (centered && coverage(a.cells).risk - coverage(b.cells).risk)
        || b.cells.length - a.cells.length).map(hit => hit.cells);
    },
  };
}
