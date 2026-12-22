// Read only the current player's snapshot. A teammate's turn and reactions
// are never predicted, even if the two heroes belong to the same seat.
import { planMove } from '../move-routes.js';
import { positionKey, positionsToSet } from '../vfx.js';
import { aligned, body, closestStops, distance, status, targets, trait } from './team-geometry.js';
import { linkAdvice } from './team-links.js';
import { weatherAdvice } from './team-weather.js';
import { supportAdvice, revivalAdvice } from './team-support.js';
import { positionAdvice } from './team-position.js';
import { attackAdvice } from './team-attack.js';

const visible = u => u?.id && u.position && u.alive !== false && !u.banished && !u.destroyed;
const present = u => visible(u) && u.occupied_cells?.length !== 0;
const hero = u => present(u) && u.hero_code && !u.is_summon && !u.is_clone && !u.is_army_soldier;
const label = u => u.hero_code === 'excel_r188' ? '洁拉' : u.name;

function shieldShot(actor, ally, units, available) {
  if (ally.hero_code !== 'excel_r387' || !trait(ally, '借盾远射')
      || !trait(actor, '飞行') || actor.cannot_attack) return null;
  const shot = available.find(a => a.kind === 'attack' && a.code === 'attack'
    && !a.preview?.selection && !a.preview?.cell_targeted_attack);
  if (!shot) return null;
  for (const enemy of units) {
    if (!present(enemy) || enemy.player_id == null || enemy.player_id === actor.player_id
        || enemy.physical_immunity || enemy.cannot_be_targeted || !targets(shot, enemy)
        || (!enemy.stealth_revealed && status(enemy, '隐身'))
        || (actor.performed_active_skill && trait(enemy, '技能后免伤'))) continue;
    // Melee uses the nearest pair of occupied squares, even for large targets.
    if (body(actor).some(a => body(enemy).some(b => distance(a, b) <= 1))) continue;
    for (const from of body(actor)) for (const to of body(enemy)) {
      if (!aligned(from, to) || !shot.preview.cells?.some(p => distance(p, to) === 0)) continue;
      const dx = Math.sign(to.x - from.x);
      const dy = Math.sign(to.y - from.y);
      const line = Array.from({length:distance(from, to)}, (_, i) =>
        ({x:from.x + (i + 1) * dx, y:from.y + (i + 1) * dy}));
      if (line.slice(0, -1).some(p => body(ally).some(q => distance(p, q) === 0))) {
        return {tone:'attack', cells:line, caption:'借盾射线',
          text:`穿过盾虫远程普攻${enemy.name}，这次攻击的攻值加1。`};
      }
    }
  }
  return null;
}

function dragonMana(actor, ally, team) {
  const rider = actor.hero_code === 'dragon_rider' ? actor : ally;
  const mage = rider === actor ? ally : actor;
  if (rider.hero_code !== 'dragon_rider' || !trait(rider, '龙骑统御') || mage.role !== '法师') return null;
  const mages = team.filter(u => u.id !== rider.id && u.role === '法师');
  const cells = rider === actor ? mages.flatMap(body) : body(rider);
  return {tone:'support', cells,
    text:`我方有${mages.length}名法师。龙骑回合开始时，每名在场法师帮他回1魔，最多回满。`};
}

// Single-cell ordinary landings only. The movement graph distinguishes
// transit steps from legal destinations and applies the real movement cost.
function landingsFor(actor, units, move, shared) {
  if (actor.mounted_on_unit_id || actor.cannot_move || actor.cannot_normal_move || body(actor).length !== 1
      || move?.selection?.mode !== 'move_path' || !move.selection.step_costs || !move.cells?.length) return [];
  const occupied = positionsToSet(units.filter(present).flatMap(body));
  const plan = shared.mountPlan ??= planMove(move, actor.position, []);
  return [...plan.steps, ...plan.routes.values()].filter(node => node.canStop && !occupied.has(positionKey(node.anchor)));
}

// Only the multi-target chain shields share this targeting rule. Personal
// protection and active shield skills have their own effects.
const walls = new Set(['light_wall', 'magic_wall', 'stone_wall', 'ice_wall', 'water_wall',
  'fire_wall', 'holy_wall', 'hell_wall', 'hell_wall_free', 'magic_shield', 'ion_shield', 'quantum_shield']);

function wallAdvice({actor, ally, units, stops}, wall, casting) {
  const guard = casting ? actor : ally;
  const cost = wall?.mana_cost_per_target ?? wall?.mana_cost;
  const range = guard.stats?.attack_range;
  if (!wall || guard.cannot_use_skills || status(guard, '心眼封锁') || wall.cooldown_remaining > 0 || !(range > 0)
      || !(cost >= 0 && guard.mana >= cost) || wall.extra_turn_uses_available
      || (wall.max_uses_per_turn != null && wall.uses_this_turn >= wall.max_uses_per_turn)
      || (wall.max_uses_per_battle != null && wall.uses_this_battle >= wall.max_uses_per_battle)) return null;
  const price = cost ? `留${cost}魔` : '无需留魔';
  const name = wall.name;
  const friend = casting ? ally : actor;
  const target = friend.mounted_on_unit_id ? units.find(u => u.id === friend.mounted_on_unit_id) : friend;
  if (!present(target) || target.cannot_be_targeted || target.player_id !== actor.player_id
      || status(target, '心眼封锁') || status(target, '终结') || status(target, '烈火罩')
      || trait(target, '亚历山大技能效果免疫') || trait(target, '世界之种技能效果免疫')) return null;
  // The passive is never an available active action. Its preview still exposes
  // actual recipients, including mounts, and the current affordable limit.
  const fixed = body(casting ? target : guard);
  const inLine = p => fixed.some(q => aligned(p, q) && distance(p, q) <= range);
  if (body(casting ? guard : target).some(inLine)) {
    if (casting && (!targets(wall, target) || wall.preview.selection?.max_targets === 0)) return null;
    const text = casting
      ? `${target.name}在${name}范围内。${price}，受击时可连锁加临时盾。`
      : cost ? `${label(guard)}还剩${guard.mana}魔，${name}每护一人需${cost}魔。尽量在${range}格内保持对齐。`
      : `${label(guard)}的${name}可免费连锁加盾。尽量在${range}格内保持对齐。`;
    return {tone:'support', priority:casting ? 58 : 57, cells:fixed, text};
  }
  if (status(actor, '致盲') && actor.mana < 1 + (casting ? cost : 0)) return null;
  const cells = closestStops(stops, inLine);
  if (!cells.length) return null;
  return {tone:'move', priority:casting ? 49 : 50, cells, text:casting
    ? `与${target.name}在${range}格内对齐，${price}，可用${name}保护队友。`
    : `与${label(guard)}在${range}格内对齐，就在${name}的保护范围内。`};
}

// Rank once across the whole team. Inspecting a specific unit narrows the
// search to that partner, even when someone else has a higher-priority cue.
export function teamworkAdvice(actor, subject, battle, actions) {
  const attached = visible(actor) && actor.hero_code === 'excel_r208' && status(actor, '埃德附体')
    && !actor.is_clone && !actor.is_summon && !actor.is_army_soldier;
  if ((!hero(actor) && !attached) || !visible(subject) || actor.player_id == null || actor.player_id !== subject.player_id
      || !battle?.units?.some(u => u.id === actor.id) || battle.winner || battle.pending_chain
      || battle.pending_damage_choice || battle.pending_respawn || !actions?.actions) return null;
  const units = battle.units.filter(u => visible(u) && (u.player_id === actor.player_id
    || (present(u) && (u.stealth_revealed || !status(u, '隐身')))));
  const team = units.filter(u => hero(u) && u.player_id === actor.player_id);
  const self = actor.id === subject.id;
  const allies = units.filter(u => u.player_id === actor.player_id && u.id !== actor.id
    && !u.is_army_soldier && (self || subject.id === u.id));
  const left = actions.attacks_left ?? actor.attacks_per_turn - actor.attacks_used;
  const available = actions.actions.filter(a => a.available && !(a.kind === 'skill' && actor.cannot_use_skills)
    && (a.kind !== 'attack'
    || (!actor.cannot_attack && !(left < (a.attack_use_cost ?? 1))
        && !(actor.mana < 1 && status(actor, '致盲')))));
  const move = actions.can_move !== false && available.find(a => a.kind === 'move')?.preview;
  const fields = (battle.field_effects ?? []).filter(f => f.active !== false);
  const special = name => fields.some(f => f.name?.startsWith('BP特殊模式：') && f.name.includes(name));
  const noReactions = special('真男人模式');
  const fixedTeam = special('不是，这怎么有根铁链?');
  let landings;
  const shared = {};
  const stops = () => landings ??= fixedTeam ? [] : landingsFor(actor, units, move, shared);
  const ctx = {actor, team, units, battle, actions, available, stops, special, shared};
  let best = self ? revivalAdvice(ctx) : null;
  function consider(hint, priority = hint?.priority) {
    if (hint && (!best || priority > best.priority)) best = {...hint, priority};
  }
  const shields = actions.actions.filter(a => walls.has(a.code));
  for (const ally of allies) {
    const pair = {...ctx, ally};
    consider(linkAdvice(pair));
    if (attached || !hero(ally)) continue;
    consider(shieldShot(actor, ally, units, available), 88);
    if (!fields.some(f => f.name === '光与暗之龙：暗态禁回魔')) consider(dragonMana(actor, ally, team), 60);
    consider(weatherAdvice(pair));
    consider(supportAdvice(pair));
    consider(positionAdvice(pair));
    consider(attackAdvice(pair));
    if (noReactions || special('真回合制') || best?.priority >= 58) continue;
    for (const wall of shields) consider(wallAdvice(pair, wall, true));
    for (const skill of ally.skills ?? []) {
      if (walls.has(skill.code)) consider(wallAdvice(pair, skill, false));
    }
  }
  return best;
}
