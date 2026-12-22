// Public geometric reference only. Use the engine anchor (the last path step),
// not the square the pointer aimed at on a large body.
import { bundleFor, unitFootprintCellsAt, unitOccupiedCells } from '../core/net.js';
import { state } from '../core/state.js';

const reachCellKey = p => p.x + ',' + p.y;
const reachHidden = unit => !unit.stealth_revealed && unit.statuses?.some(s => s.name === '隐身');
const reachPresent = unit => unit?.id && unit.position && unit.alive !== false && !unit.banished
  && !unit.destroyed && unit.occupied_cells?.length !== 0;

function reachProfile(unit) {
  const siege = unit.siege_family;
  const moon = unit.traits?.some(t => t.name === '月下射术');
  return {
    range: unit.cannot_attack || (unit.siege_reload_cycle && !unit.siege_loaded)
      ? 0 : Math.floor(unit.stats?.attack_range || 0),
    direct: moon || unit.traits?.some(t => t.name === '骑手直击'),
    all: moon || siege === 'cannon' || siege === 'tower'
      || unit.statuses?.some(s => s.name === '水晶球' || s.name === '影神力。重力波')
      || unit.traits?.some(t => t.name === '九宫闪灵' || t.name === '全场指定'),
    cannon: siege === 'cannon',
  };
}

// Eight-direction alignment is symmetric. Index the squares from which a
// target can be hit, and the squares each enemy covers, once per snapshot.
function indexReach(index, entry, attack, board) {
  const r = attack.range;
  if (!Number.isFinite(r) || r <= 0) return;
  for (const origin of entry.cells) {
    const right = Math.min(board.width - 1, origin.x + r);
    const bottom = Math.min(board.height - 1, origin.y + r);
    for (let y = Math.max(0, origin.y - r); y <= bottom; y++) {
      for (let x = Math.max(0, origin.x - r); x <= right; x++) {
        const dx = Math.abs(x - origin.x);
        const dy = Math.abs(y - origin.y);
        if (!attack.all && dx && dy && dx !== dy) continue;
        const k = x + ',' + y;
        if (!index.has(k)) index.set(k, new Set());
        index.get(k).add(entry);
      }
    }
  }
}

function reachMatches(index, cells, outgoing) {
  const hits = new Set();
  for (const cell of cells) {
    for (const entry of index.get(reachCellKey(cell)) || []) {
      // Cannon minimum distance is between bodies, even for a hit on a far corner.
      if ((outgoing || entry.attack).cannon && cells.some(a => entry.cells.some(b =>
        Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y)) < 2))) continue;
      hits.add(entry.id);
    }
  }
  return [...hits];
}

// This is a map of public attack geometry, not a forecast of enemy moves.
function visibleOpponents(battle, team) {
  return (battle.units || []).filter(unit => reachPresent(unit) && unit.player_id != null
    && unit.player_id !== team && !reachHidden(unit));
}

export function enemyRange(team, unitId = null) {
  const battle = state.battle;
  const cells = new Set();
  if (!battle?.board || team == null) return cells;
  const ranges = new Map();
  for (const unit of visibleOpponents(battle, team)) {
    if (unitId != null && unit.id !== unitId) continue;
    const entry = {id:unit.id, cells:unitOccupiedCells(unit), attack:reachProfile(unit)};
    indexReach(ranges, entry, entry.attack, battle.board);
  }
  for (const [key, entries] of ranges) {
    const [x, y] = key.split(',').map(Number);
    for (const entry of entries) {
      const minimum = entry.attack.cannon ? 2 : 1;
      if (entry.cells.some(p => Math.max(Math.abs(x-p.x), Math.abs(y-p.y)) < minimum)) continue;
      cells.add(key);
      break;
    }
  }
  return cells;
}

export function prepareMoveReach(actor) {
  const battle = state.battle;
  if (!reachPresent(actor) || !battle?.board || battle.winner || battle.pending_chain
      || battle.pending_damage_choice || battle.pending_respawn || actor.cannot_normal_move
      || actor.cannot_move || !battle.units?.some(u => u.id === actor.id)) return null;
  const actions = bundleFor(actor.id)?.actions;
  const basic = actions?.actions?.find(a => a.kind === 'attack' && a.code === 'attack');
  if (basic?.preview?.cell_targeted_attack || basic?.preview?.selection) return null;
  const own = reachProfile(actor);
  const left = actions?.attacks_left ?? actor.attacks_per_turn - actor.attacks_used;
  if (basic?.available === false || left < (basic?.attack_use_cost ?? 1)) own.range = 0;
  const offsets = unitFootprintCellsAt(actor, {x:0, y:0});
  const targets = new Map();
  const threats = new Map();
  const mounts = new Map();
  const concealed = reachHidden(actor);
  const occupied = new Set();
  for (const unit of battle.units) {
    if (!reachPresent(unit) || unit.id === actor.id || unit.player_id == null) continue;
    const ally = unit.player_id === actor.player_id;
    if (!ally && reachHidden(unit)) continue;
    const cells = unitOccupiedCells(unit);
    if (concealed) for (const cell of cells) occupied.add(reachCellKey(cell));
    if (ally) {
      // Only use the final landing, so stepping off a mount restores the
      // rider's own footprint. Do not infer eligibility from a hero's name.
      if (actor.mounted_on_unit_id === unit.id || (!actor.is_mount && !actor.standable_terrain
          && offsets.length === 1 && (unit.allows_multiple_riders || unit.mount_owner_id === actor.id))) {
        for (const cell of cells) mounts.set(reachCellKey(cell), {unit, cells});
      }
      continue;
    }
    const entry = {id:unit.id, cells, attack:reachProfile(unit)};
    if (!unit.cannot_be_targeted && (!unit.mounted_on_unit_id || own.direct)) {
      indexReach(targets, entry, own, battle.board);
    }
    // Last turn's spent actions say nothing about the enemy's next turn.
    indexReach(threats, entry, entry.attack, battle.board);
  }
  return destination => {
    if (!Number.isInteger(destination?.x) || !Number.isInteger(destination?.y)) return null;
    const body = offsets.map(p => ({x:destination.x + p.x, y:destination.y + p.y}));
    if (!body.length || body.some(p => p.x < 0 || p.y < 0 ||
        p.x >= battle.board.width || p.y >= battle.board.height)) return null;
    const mount = mounts.get(reachCellKey(body[0]));
    const mounted = mount && body.every(p => mounts.get(reachCellKey(p))?.unit === mount.unit);
    const recipient = mounted ? mount.unit : actor;
    const receivingBody = mounted ? mount.cells : body;
    return {
      targets: concealed && body.some(p => occupied.has(reachCellKey(p))) ? [] : reachMatches(targets, body, own),
      threats: recipient.cannot_be_targeted || reachHidden(recipient) ? [] : reachMatches(threats, receivingBody),
    };
  };
}

export function moveReach(actor, destination) {
  return prepareMoveReach(actor)?.(destination) ?? null;
}
