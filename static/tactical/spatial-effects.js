// Effects are derived from committed public frames, never from a proposed
// target or a skill name. Keep board coordinates until the layer is drawn.
function spatialCell(cell) {
  return cell && Number.isFinite(cell.x) && Number.isFinite(cell.y) ? cell : null;
}

function spatialDistance(a, b) {
  return Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y));
}

export function actionMotion(event, battle) {
  if (!event || event.metadata?.vfx_style) return null;
  const units = battle?.units || [];
  const actor = units.find(unit => unit.id === event.actor_id);
  const source = spatialCell(event.source_cell) || spatialCell(actor?.position);
  // An evasion's reaction target can be the attacker. Draw the footprint
  // left behind by the moving defender, not a spell on the attacker.
  if (event.action_code === 'evasion') {
    const target = spatialCell(actor?.position) || source;
    if (!target) return null;
    return {kind:source && spatialDistance(source, target) ? 'evade' : 'dodge', source, target};
  }
  const cells = (event.target_cells || []).filter(spatialCell);
  const targets = cells.length ? cells : (event.target_unit_ids || [])
    .map(id => units.find(unit => unit.id === id)?.position).filter(spatialCell);
  if (!targets.length) return null;
  const target = targets[0];
  if (event.kind === 'defense') {
    const reason = event.defense_reason;
    const body = targets.length > 1 ? targets : undefined;
    if (reason === 'shield_break' || reason === 'shield_half_break') return {kind:'shatter', target, body};
    if (reason === 'shield' || event.action_code === 'block') return {kind:'guard', target, body};
    return null;
  }
  if (event.kind !== 'attack' && event.kind !== 'skill') return null;
  if (targets.length > 1) {
    // A basic attack against a large body also reports all its tiles.
    // Preserve genuine area attacks (even if they hit only one unit).
    const body = event.kind === 'attack' && event.target_unit_ids?.length === 1
      && units.find(unit => unit.id === event.target_unit_ids[0])?.occupied_cells;
    if (body?.length !== targets.length ||
        !targets.every(cell => body.some(p => !spatialDistance(p, cell)))) return {kind:'area', targets};
  }
  if (event.kind !== 'attack' || !source) return null;
  // An adjacent edge is a melee hit even when the two anchors are far apart.
  const origins = actor?.occupied_cells?.some(p => !spatialDistance(p, source)) ? actor.occupied_cells : [source];
  let hit = null;
  for (const from of origins) for (const to of targets) {
    const distance = spatialDistance(from, to);
    if (distance && (!hit || distance < hit.distance)) {
      hit = {kind:distance === 1 ? 'melee' : 'ranged', source:from, target:to, distance};
    }
  }
  return hit;
}

// Only visible, surviving units with an observed net recovery qualify.
// In particular, a higher maximum HP or reappearance isn't a heal. Group
// simultaneous recoveries so an army-wide heal schedules one render.
export function healingMotions(before, after, beats) {
  const gains = new Map();
  if (!before?.units?.length || !after?.units?.length) return gains;
  const old = new Map(before.units.map(unit => [unit.id, unit]));
  for (const unit of after.units) {
    const prior = old.get(unit.id);
    if (!prior?.position || !unit.position || prior.banished || unit.banished ||
        prior.alive === false || unit.alive === false || prior.destroyed || unit.destroyed ||
        prior.max_hp !== unit.max_hp || !Number.isFinite(prior.hp) || !Number.isFinite(unit.hp) ||
        unit.hp <= prior.hp) continue;
    const beat = beats.find(({event}) => event.kind === 'skill' && (
      event.target_unit_ids?.includes(unit.id) ||
      event.target_cells?.some(cell => cell.x === unit.position.x && cell.y === unit.position.y)));
    const delay = beat?.delay || 0;
    if (!gains.has(delay)) gains.set(delay, []);
    gains.get(delay).push({kind:'heal', target:unit.position});
  }
  return gains;
}

// Start the projectile earlier for a longer shot. The contact time, damage
// number and health trail all keep their existing shared deadline.
export function attackLead(motion, windup) {
  if (motion?.kind === 'melee') return windup * .4;
  if (motion?.kind === 'ranged') return windup * Math.min(.87, .45 + motion.distance * .065);
  return 0;
}

export function motionNode(motion, duration, flight, theme) {
  const node = document.createElement('div');
  node.className = 'combat-motion motion-' + motion.kind + ' theme-' + theme;
  node.setAttribute?.('aria-hidden', 'true');
  node.style.setProperty('--motion-time', duration + 'ms');
  node.style.setProperty('--flight', flight + 'ms');
  if (motion.kind === 'area') {
    // A board-wide skill costs one animated path rather than a sprite and
    // shadow animation per tile. Each subpath radiates at the same time.
    const ns = 'http://www.w3.org/2000/svg';
    if (document.createElementNS) {
      const svg = document.createElementNS(ns, 'svg');
      svg.append(document.createElementNS(ns, 'path'));
      node.append(svg);
    }
  } else {
    const count = {shatter:7, heal:3, evade:3}[motion.kind] || 0;
    for (let i = 0; i < count; i++) {
      const bit = document.createElement('i');
      bit.style.setProperty('--step', String(i));
      node.append(bit);
    }
  }
  return node;
}

// pointAt resolves mirrored chess cells or tactical board cells relative
// to the actual overlay. Repositioning never restarts a running animation.
export function placeMotion(node, motion, pointAt) {
  if (motion.kind === 'area') {
    const path = node.firstElementChild?.firstElementChild;
    if (!path) return;
    let d = '';
    let size;
    for (const cell of motion.targets) {
      const p = pointAt(cell);
      if (!p) continue;
      size = p.size;
      const r = Math.round(size * 3.3) / 10;
      d += 'M' + (p.x - r).toFixed(1) + ' ' + p.y.toFixed(1) + 'a' + r + ' ' + r + ' 0 1 0 ' + (r * 2) + ' 0a' +
        r + ' ' + r + ' 0 1 0 ' + (-r * 2) + ' 0Z';
    }
    if (size) node.style.fontSize = size + 'px';
    if (path.getAttribute('d') !== d) path.setAttribute('d', d);
    return;
  }
  const target = pointAt(motion.target);
  const source = motion.source && pointAt(motion.source);
  node.hidden = !target || (motion.kind === 'ranged' && !source);
  if (node.hidden) return;
  // Block effects belong on the whole defending piece, not just its anchor.
  const body = motion.body?.map(pointAt).filter(Boolean);
  node.style.left = (body?.length ? body.reduce((sum, point) => sum + point.x, 0) / body.length : target.x) + 'px';
  node.style.top = (body?.length ? body.reduce((sum, point) => sum + point.y, 0) / body.length : target.y) + 'px';
  node.style.fontSize = target.size + 'px';
  if (!source) return;
  const dx = target.x - source.x;
  const dy = target.y - source.y;
  node.style.setProperty('--from-x', -dx + 'px');
  node.style.setProperty('--from-y', -dy + 'px');
  node.style.setProperty('--heading', Math.atan2(dy, dx) + 'rad');
}
