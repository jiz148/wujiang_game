// A pattern is already a complete legal payload. The picker only presents
// alternatives and public coverage, never infers extra squares or submits.
import { allUnits, unitOccupiedCells } from '../core/net.js';
import { vectorHeading } from './compass.js';
import { unitIsSelectableTarget } from './targeting.js';
import { positionKey } from './vfx.js';
import { state } from '../core/state.js';

export function rangeCoverage(action, actor) {
  if (!actor) return null;
  const allowed = new Set(action.preview?.target_unit_ids || []);
  const byCell = new Map();
  for (const unit of allUnits()) {
    if (!unit.position || unit.alive === false || unit.destroyed || !unitIsSelectableTarget(unit)) continue;
    // Some previews publish geometry alone. Count a visible mount only once,
    // and allow explicit rider IDs when the skill really can target a rider.
    if (allowed.size ? !allowed.has(unit.id) : unit.mounted_on_unit_id) continue;
    for (const cell of unitOccupiedCells(unit)) {
      const key = positionKey(cell);
      if (!byCell.has(key)) byCell.set(key, []);
      byCell.get(key).push(unit);
    }
  }
  // Damage is a caution, not a prediction of post-chain HP. For utility or
  // mixed support skills show geometric coverage without claiming injury.
  const description = action.description || "";
  const damaging = description.replace(/(?:没有|无|不造成|不产生|不受|免受|不会造成)(?:任何|直接|实际|即时)?伤害|不扣血/g, "");
  const offensive = action.kind === "attack" || (/伤害|扣血/.test(damaging)
    && !/治疗|回复|恢复|减免|仅对敌|只对敌/.test(description));
  const cache = new WeakMap();
  return cells => {
    if (cache.has(cells)) return cache.get(cells);
    const labels = new Map();
    const names = [];
    const seen = new Set();
    let enemies = 0;
    let allies = 0;
    let self = false;
    for (const cell of cells) {
      const key = positionKey(cell);
      for (const unit of byCell.get(key) || []) {
        if (seen.has(unit.id)) continue;
        seen.add(unit.id);
        const side = unit.id === actor.id ? "己" : unit.player_id === actor.player_id ? "友" : "敌";
        if (side === "己") self = true;
        else if (side === "友") allies++;
        else enemies++;
        names.push(side + " · " + unit.name);
        labels.set(key, (labels.get(key) || "") + side);
      }
    }
    const risk = offensive ? allies + Number(self) : 0;
    const summary = ["敌 " + enemies, allies && "友 " + allies, self && "自身", risk && "留意误伤"]
      .filter(Boolean).join(" · ");
    const result = {labels, risk, summary, names:names.join("、"), enemies, allies, self};
    cache.set(cells, result);
    return result;
  };
}

// Use the centre of the *actual* (possibly clipped) footprint, relative
// to the clicked cell. Ambiguous headings must not lose legal alternatives.
export function rangeDirections(choices, anchor) {
  if (!anchor || choices.length < 2 || choices.length > 9) return [];
  const seen = new Set();
  const directions = [];
  for (const cells of choices) {
    const xs = cells.map(p => p.x);
    const ys = cells.map(p => p.y);
    const dx = Math.sign(Math.min(...xs) + Math.max(...xs) - 2 * anchor.x);
    const dy = Math.sign(Math.min(...ys) + Math.max(...ys) - 2 * anchor.y);
    const heading = vectorHeading(dx, dy) || {index:4, name:"居中", arrow:"◎"};
    if (seen.has(heading.index)) return [];
    seen.add(heading.index);
    directions.push({cells, heading, dx, dy});
  }
  return directions.sort((a, b) => a.heading.index - b.heading.index);
}

export function renderRangePicker(tools, note, brush, choices, anchor, selected, pick) {
  const coverage = brush?.shapes?.coverage;
  const active = coverage && brush.values.length && coverage(brush.values);
  const directions = active && selected ? rangeDirections(choices, anchor) : [];
  tools.classList.toggle("has-range-pad", Boolean(directions.length));
  note.classList.toggle("has-risk", Boolean(active?.risk));
  note.title = active?.names || "";
  if (active) note.textContent = (directions.length ? "" : note.textContent + " · ") + active.summary;
  if (active && state.room?.tutorial?.lesson_id) {
    note.textContent = "敌 " + active.enemies + " · 友 " + (active.allies+Number(active.self)) + (active.risk ? " ⚠ 误伤" : "");
  }
  let pad = tools.querySelector(".range-pad");
  if (!directions.length) {
    pad?.remove();
    return false;
  }
  if (!pad) {
    pad = document.createElement("div");
    pad.className = "range-pad";
    pad.setAttribute("role", "group");
    pad.setAttribute("aria-label", "以点选格为准调整范围");
    tools.prepend(pad);
  }
  // Keep focus across ordinary room refreshes and direction changes.
  while (pad.children.length > directions.length) pad.lastElementChild.remove();
  directions.forEach(({cells, heading, dx, dy}, i) => {
    const button = pad.children[i] || document.createElement("button");
    const result = coverage(cells);
    button.type = "button";
    button.style.gridColumn = String(dx + 2);
    button.style.gridRow = String(dy + 2);
    button.textContent = heading.arrow;
    if (state.room?.tutorial?.lesson_id) button.dataset.lessonArea=JSON.stringify(cells);
    else delete button.dataset.lessonArea;
    button.title = [heading.name, result.summary, result.names].filter(Boolean).join("　");
    button.setAttribute("aria-label", heading.name + " · " + result.summary);
    button.setAttribute("aria-pressed", String(selected === cells));
    button.classList.toggle("has-risk", Boolean(result.risk));
    button.onclick = () => pick(cells);
    if (!button.parentNode) pad.append(button);
  });
  return true;
}
