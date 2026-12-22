// Search only the active player's movement graph. A waypoint is a commitment:
// a click extends that exact prefix, never re-routes it behind the player.
import { positionKey, positionsToSet } from './vfx.js';

function advance(node, i, selection) {
  const cost = selection.step_costs[positionKey(node.anchor)]?.[i];
  if (!cost || node.cost + cost > selection.max_steps) return null;
  const dx = i % 3 - 1;
  const dy = Math.floor(i / 3) - 1;
  const anchor = {x:node.anchor.x + dx, y:node.anchor.y + dy};
  const turns = node.turns + Number(node.last != null && node.last !== i);
  const total = node.cost + cost;
  if ((turns || selection.no_straight) && selection.turn_budget != null && total > selection.turn_budget) return null;
  return {anchor, path:[...node.path,anchor], cost:total, last:i, turns,
    diagonals:node.diagonals + Number(Boolean(dx && dy)), dx, dy};
}

function prefix(origin, chosen, selection) {
  let node = {anchor:origin, path:[], cost:0, turns:0, diagonals:0};
  for (const p of chosen) {
    const dx = p.x - node.anchor.x;
    const dy = p.y - node.anchor.y;
    if (Math.max(Math.abs(dx), Math.abs(dy)) !== 1) return null;
    node = advance(node, (dy+1)*3 + dx+1, selection);
    if (!node) return null;
  }
  return node;
}

// Equal-cost routes prefer fewer steps, then a straight line over a zig-zag.
function compare(a, b) {
  return a.cost - b.cost || a.path.length - b.path.length ||
    a.diagonals - b.diagonals || a.turns - b.turns;
}

export function planMove(preview, origin, chosen, aim = p => p, search = true) {
  const spec = preview.selection;
  if (!spec.step_costs || !origin) return null; // Older snapshots retain manual controls.
  const head = prefix(origin, chosen, spec);
  const routes = new Map();
  const steps = [];
  if (!head) return {routes, steps, canStop:false, spent:0};
  const stops = positionsToSet(preview.cells);
  const startKey = positionKey(origin);
  const canLand = node => {
    const key = positionKey(node.anchor);
    if (spec.no_straight && !node.turns) return false;
    // Some charges only apply outside normal range. A slow, straight
    // route through plants cannot claim a bonus when a cheaper detour fits.
    if (spec.extension_only && node.cost > spec.turn_budget &&
        spec.step_costs[key]?.[4] <= spec.turn_budget) return false;
    return stops.has(key) || key === startKey;
  };
  const canStop = chosen.length > 0 && canLand(head);
  const stateKey = node => positionKey(node.anchor) + (spec.turn_budget != null && !node.turns ? "/straight" : "");
  const queue = [head];
  const best = new Map([[stateKey(head), head]]);
  const previous = positionsToSet(chosen);
  while (queue.length) {
    const node = queue.pop();
    // A straight approach may keep a charge bonus even when another route
    // to the same square is cheaper. Keep both available for the next step.
    if (best.get(stateKey(node)) !== node) continue;
    for (let i = 0; i < 9; ++i) {
      if (i === 4) continue; // Centre holds the minimum cost, not a step.
      const next = advance(node, i, spec);
      if (!next) continue;
      next.point = aim(next.anchor);
      next.canStop = canLand(next);
      if (node === head && (next.canStop || next.cost < spec.max_steps)) steps.push(next);
      if (!search) continue;
      const key = stateKey(next);
      if (best.has(key) && compare(next, best.get(key)) >= 0) continue;
      best.set(key, next);
      if (next.cost < spec.max_steps) queue.push(next);
      if (node === head || !next.canStop || !stops.has(positionKey(next.anchor))
          || previous.has(positionKey(next.anchor))) continue;
      const pointKey = positionKey(next.point);
      if (!routes.has(pointKey) || compare(next, routes.get(pointKey)) < 0) routes.set(pointKey, next);
    }
    queue.sort((a,b) => compare(b,a));
  }
  // One-step clicks, including manual transit steps, keep their original meaning.
  for (const step of steps) routes.delete(positionKey(step.point));
  return {routes, steps, canStop, spent:head.cost};
}
