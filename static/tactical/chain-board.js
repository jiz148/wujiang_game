// Keep the declaration, response preview and staged target separate. None of
// these marks participates in hit testing or supplies a target to an action.
import { $ } from '../core/dom.js';
import { boardUnits, unitOccupiedCells, stagedBackstepRetreatCell, stagedBackstepTargetId } from '../core/net.js';
import { friendlyFire } from './chain-response.js';
import { responseTargets, shieldChoice } from './chain-targets.js';
import { stagedMultiTargetIds } from './targeting.js';

function draw(parent, tag, attrs = {}) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  parent.append(node);
  return node;
}

// Work in displayed pixels. The SVG lives inside the board transform, so it
// follows camera movement without relying on a guessed square size or gap.
function box(node, board) {
  const rect = node.getBoundingClientRect();
  return {x:rect.left - board.left + rect.width / 2, y:rect.top - board.top + rect.height / 2,
    w:rect.width, h:rect.height};
}

function arrow(layer, from, to) {
  if (!from || !to || from === to) return;
  const dx = to.x - from.x, dy = to.y - from.y;
  const distance = Math.hypot(dx, dy);
  if (distance < (from.w + to.w) / 2) return; // A rider can share its mount's square.
  // Use the space between the rounded corners when adjacent rings almost touch.
  const inset = distance - (from.w + to.w) / 2 < 8;
  const start = from.w / 2 + 1;
  const end = distance - (inset ? to.w * .37 : to.w / 2 + 1);
  const length = end - start;
  const tip = Math.max(5, Math.min(11, length + 1));
  const wing = Math.min(7, tip * .9);
  const path = draw(layer, "g", {
    transform:"translate(" + from.x + " " + from.y + ") rotate(" + Math.atan2(dy, dx) * 180 / Math.PI + ")"
      + (inset ? " translate(0 " + Math.min(from.h, to.h)*.36 + ")" : "")
  });
  if (length > tip) draw(path, "line", {x1:start, x2:end - tip + 2});
  draw(path, "path", {d:"M" + end + " 0l-" + tip + " " + wing + "v-" + 2 * wing + "Z"});
}

function label(layer, unit, roles, obstacles, board) {
  const {x, y, w, h} = unit;
  const font = w < 40 ? 11 : 12;
  const gap = w < 40 ? 5 : 7;
  const caption = roles.map(([name]) => name).join("·");
  const width = caption.length * font + 8;
  const height = font + 6;
  const dy = (h + height) / 2 + gap;
  const dx = (unit.safeWidth + width) / 2 + gap;
  // Prefer the opposite side for a combined badge in a tight row.
  const first = roles.length > 1 && w < 48 ? -dy : dy;
  const rows = [[x, y+first], [x, y-first]];
  const sides = [[x+dx, y], [x-dx, y]];
  const positions = w < 20 && roles.length === 1 ? sides.concat(rows) : rows.concat(sides);
  for (const [cx, cy] of positions) {
    if (cx < width/2 || cx > board.width-width/2 || cy < height/2 || cy > board.height-height/2) continue;
    if (obstacles.some(b => Math.abs(cx-b.x)*2 < b.w+width+3 && Math.abs(cy-b.y)*2 < b.h+height+3)) continue;
    const pill = draw(layer, "g", {class:"chain-badge " + roles[0][1],
      transform:"translate(" + cx + " " + cy + ")"});
    draw(pill, "rect", {x:-width/2, y:-height/2, width, height, rx:4});
    draw(pill, "text", {"font-size":font, y:font*.34}).textContent = caption;
    obstacles.push({x:cx, y:cy, w:width, h:height});
    return;
  }
}

export function renderChainBoard(chain, action, {targeting = false, target = null, targetIds} = {}) {
  const world = $("board-world");
  if (!world) return;
  const old = world.querySelector(".chain-board");
  if (old) {
    old.remove();
    for (const piece of world.querySelectorAll(".chain-dim")) piece.classList.remove("chain-dim");
  }
  if (!chain?.current_unit_id) return;
  const board = $("board").getBoundingClientRect();
  if (!board.width || !board.height) return;
  const pieces = new Map(Array.from(world.querySelectorAll(".board-piece[data-unit-id]"), p => [p.dataset.unitId, p]));
  const shown = new Map();
  const obstacles = [];
  for (const unit of boardUnits()) {
    const piece = pieces.get(unit.id);
    const ring = piece?.querySelector(".piece-ring");
    if (!ring || unit.banished || unit.alive === false) continue;
    const bounds = box(ring, board);
    if (!bounds.w || !bounds.h) continue;
    const hasStatus = unit.status_effects?.length || unit.statuses?.length;
    const safeWidth = hasStatus ? Math.max(46, bounds.w) : bounds.w;
    shown.set(unit.id, {...bounds, unit, piece, safeWidth});
    obstacles.push(bounds);
    if (hasStatus) {
      obstacles.push({...bounds, y:bounds.y-bounds.h/2-6, h:20, w:safeWidth});
    }
  }
  const current = shown.get(chain.current_unit_id);
  if (!current) return;
  for (const cue of document.querySelectorAll("#battle-readouts :is(.battle-loss,.battle-action-cue), #board-pieces .mount-health-badge")) {
    obstacles.push(box(cue, board));
  }
  const queued = chain.queued_action || {};
  const incoming = new Set(queued.reaction_target_unit_ids ?? queued.target_unit_ids ?? []);
  const source = shown.get(queued.actor_id);
  const picked = new Set(targetIds ?? stagedMultiTargetIds(action));
  const shield = shieldChoice(action, current.unit);
  if (shield?.fixed) picked.add(shield.unit.id);
  const retreat = stagedBackstepRetreatCell(action);
  if (retreat && stagedBackstepTargetId(action)) picked.add(stagedBackstepTargetId(action));
  if (target?.target_unit_id) picked.add(target.target_unit_id);
  const forecasts = responseTargets(action, current.unit, picked);
  const preview = action?.preview || {};
  const related = new Set([...(preview.target_unit_ids || []), ...(chain.pending_reactor_ids || []),
    ...(chain.chosen_reactions || []).map(reaction => reaction.actor_id)]);
  const secondary = new Set(preview.secondary_target_unit_ids || []);
  const atRisk = new Set(friendlyFire(action, current.unit).map(unit => unit.id));
  // Collect geometry before inserting the SVG, including large area previews.
  const svg = draw(document.createDocumentFragment(), "svg", {class:"chain-board" + (targeting ? " is-targeting" : ""),
    viewBox:"0 0 " + board.width + " " + board.height, "aria-hidden":"true"});

  const cells = new Map();
  for (const cell of $("board").querySelectorAll(".cell")) cells.set(cell.dataset.x + "," + cell.dataset.y, cell);
  const marks = new Map();
  const mark = (positions, type) => {
    for (const pos of positions || []) {
      const cell = cells.get(pos.x + "," + pos.y);
      if (cell) marks.set(cell, type);
    }
  };
  mark(preview.evasion_area || queued.target_cells, "declared");
  if (!targeting) {
    mark(preview.secondary_cells, "splash");
    mark(preview.cells, "range");
  }
  const byRole = new Map();
  for (const [id, item] of shown) {
    const roles = [];
    if (item === current) roles.push(["响应","reactor"]);
    if (item === source) roles.push(["发起","origin"]);
    if (incoming.has(id)) roles.push(["目标","victim"]);
    if (secondary.has(id) && item !== current && item.unit.player_id === current.unit.player_id) {
      roles.unshift(atRisk.has(id) ? ["友伤","risk"] : ["涉及友军","ally"]);
    }
    if (picked.has(id)) {
      const effect = forecasts.get(id);
      if (effect?.label) {
        roles.length = 0;
        roles.push(["✓ " + effect.label, effect.risk ? "picked risk" : "picked"]);
      } else roles[0] = ["✓ " + (roles[0]?.[0] || "已选"),"picked"];
      mark(unitOccupiedCells(item.unit), "chosen");
    }
    if (roles.length) byRole.set(item, roles);
    if (!targeting && !roles.length && !related.has(id) && !secondary.has(id)) item.piece.classList.add("chain-dim");
  }
  if (action?.code === "evasion" && preview.outside_cells) {
    mark(preview.cells, "evade-risk");
    mark(preview.outside_cells, "evade-outside");
  }
  if (target && !preview.outside_cells) mark([target], "chosen");
  if (retreat) mark([retreat], "chosen");
  for (const [cell, type] of marks) {
    const {x,y,w,h} = box(cell, board);
    draw(svg, "rect", {class:type, x:x-w/2, y:y-h/2, width:w, height:h, rx:4});
    if (type.startsWith("evade-")) {
      const size = Math.min(24, Math.min(w,h) * .44);
      const glyph = draw(svg, "text", {class:"evade-glyph " + type, x, y:y + size * .34, "font-size":size});
      glyph.textContent = type === "evade-outside" ? "✓" : "!";
      if (target && +cell.dataset.x === target.x && +cell.dataset.y === target.y) {
        draw(svg, "rect", {class:"chosen", x:x-w/2+4, y:y-h/2+4, width:w-8, height:h-8, rx:3});
      }
    }
  }
  for (const [item, roles] of byRole) {
    const {x,y,w,h} = item;
    const r = Math.max(w,h) / 2 + 2;
    draw(svg, "rect", {class:"chain-outline " + roles[0][1], x:x-r, y:y-r,
      width:r*2, height:r*2, rx:Math.min(9, r*.4)});
  }
  if (!targeting && source && incoming.size) {
    // Clip long links at intervening pieces so a line never crosses a name.
    const mask = draw(draw(svg, "defs"), "mask", {id:"chain-link-mask", maskUnits:"userSpaceOnUse",
      x:0, y:0, width:board.width, height:board.height});
    draw(mask, "rect", {width:"100%", height:"100%", fill:"white"});
    for (const {x,y,w,h} of shown.values()) draw(mask, "ellipse", {cx:x, cy:y, rx:w/2, ry:h/2, fill:"black"});
    const links = draw(svg, "g", {class:"chain-links", mask:"url(#chain-link-mask)"});
    for (const id of incoming) arrow(links, source, shown.get(id));
  }
  for (const [item, roles] of byRole) label(svg, item, roles, obstacles, board);
  world.append(svg);
}
