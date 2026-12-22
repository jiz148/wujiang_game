// Advice reads one public snapshot. In particular, a future firing line
// is only geometry, never permission to select an enemy or submit an action.
import { unitFootprintCellsAt, unitHasLargeFootprint, unitOccupiedCells } from '../../core/net.js';
import { state } from '../../core/state.js';
import { attackGuide, withinAttackGuide } from '../attack-guide.js';
import { describeAttack } from '../attack-preview.js';
import { prepareMoveReach } from '../move-reach.js';
import { planMove } from '../move-routes.js';
import { movePathSelection, moveReference } from '../targeting.js';
import { positionKey, positionsToSet, trimNumber } from '../vfx.js';
import { counterRisk, trait } from './team-geometry.js';

const present = u => u?.id && u.position && u.alive !== false && !u.destroyed
  && !u.banished && u.occupied_cells?.length !== 0 && u.player_id != null;
const hidden = u => !u.stealth_revealed && u.statuses?.some(s => s.name === '隐身');
const danger = text => ({text, cells:[], tone:'danger', priority:96});
const wardWarning = '先用主动技能，这回合就伤不到对方了。';
const attackCost = a => a.attack_use_cost ?? a.attack_payload?.attack_cost ?? 1;
const ordinary = a => a.code === 'attack' && !a.is_attack_variant
  && (!a.attack_payload?.attack_variant || a.attack_payload.attack_variant === 'default');

function directCells(action, target) {
  const p = action.preview;
  if (!p?.target_unit_ids?.includes(target.id) || p.selection || p.cell_targeted_attack || p.requires_target === false
      || p.allied_heal_target_ids?.includes(target.id)) return [];
  const selectable = positionsToSet(p.cells);
  return unitOccupiedCells(target).filter(c => selectable.has(positionKey(c)));
}

function attackText(action, actor, target, battle, ward) {
  const label = ordinary(action) ? '普攻' : '【' + action.name + '】';
  if (ward) {
    const defense = target.total_shields > 0 ? '对方还有盾。' : target.dodge_charges > 0 ? '当心闪避。' : '';
    return '现在可先' + label + '。' + wardWarning + defense;
  }
  if (target.total_shields > 0) {
    if (action.attack_payload?.ignore_shield || trait(actor, '普攻破魔', battle.field_effects)) {
      return '对方有盾。' + label + '的破魔生效时，能穿盾并打掉一层。';
    }
    return '对方有' + target.total_shields + '层盾，' + label + '可能被挡。可考虑带破魔的伤害。';
  }
  if (target.dodge_charges > 0) return label + '可选中，但对方还有' + target.dodge_charges + '次闪避。';
  if (!ordinary(action)) return '可用' + label + '，' + (attackCost(action) ? '消耗' + attackCost(action) + '次普攻。' : '不占普攻次数。');
  const info = describeAttack(action, actor, {statuses:[], ...target}, battle.damage_rule);
  if (info?.result === '受伤不扣血') return '可以普攻，但对方受伤也不扣血。';
  if (!info?.amount) return '现在可普攻，留意对方的连锁响应。';
  const power = actor.stats.attack;
  const guard = target.stats.defense;
  if (target.hp > 0 && target.hp === target.max_hp && trait(target, '满血半血保命', battle.field_effects)) {
    return '普攻面板伤害' + info.amount + '。注意满血时的保命特性，致命一击也可能让它剩半血。';
  }
  if (info.hpAfter === 0 && !info.conditional && !battle.field_effects?.some(e => e.variable_damage)) {
    return '普攻预计造成' + info.amount + '伤害，若无连锁或减伤，有机会击破。';
  }
  if (power <= guard) {
    return '可以普攻。攻' + trimNumber(power) + '对守' + trimNumber(guard) + '，面板伤害' + info.amount + '。';
  }
  if (target.magic_immunity) return '对方有魔免，仍可普攻。魔免本身挡不住普攻。';
  return '现在可普攻，面板伤害' + info.amount + '。留意连锁和减伤。';
}

// Keep the engine anchor for pathfinding and firing lines. Only the marker
// is shifted to the square a player actually clicks on a large body.
function firingPositions(actor, target, guide, actions, battle) {
  const move = actions.actions.find(a => a.kind === 'move' && a.code === 'move' && a.available);
  if (actions.can_move === false || actor.cannot_move || actor.cannot_normal_move
      || !movePathSelection(move)?.step_costs || !move.preview.cells?.length) return null;
  // An attack using another unit or a fixed point as its origin cannot be
  // translated with the actor. Do not speculate about such attacks.
  const body = positionsToSet(unitOccupiedCells(actor));
  if (guide.origins?.length !== body.size || guide.origins.some(p => !body.has(positionKey(p)))) return null;
  // Stealth can permit a shared landing but block the next action there.
  // Consult the board's movement overlay only for this same snapshot.
  const concealed = hidden(actor);
  const reach = concealed && state.battle === battle && prepareMoveReach(actor);
  if (concealed && !reach) return null;
  const ref = unitHasLargeFootprint(actor) ? moveReference(actor) : {x:0, y:0};
  const plan = planMove(move.preview, actor.position, [], p => ({x:p.x + ref.x, y:p.y + ref.y}));
  const stops = positionsToSet(move.preview.cells);
  const enemy = unitOccupiedCells(target);
  let cost = Infinity;
  let steps = Infinity;
  const cells = [];
  for (const node of [...plan.steps, ...plan.routes.values()]) {
    if (!node.canStop || !stops.has(positionKey(node.anchor)) || node.cost > cost
        || (node.cost === cost && node.path.length > steps)) continue;
    const origins = unitFootprintCellsAt(actor, node.anchor);
    if (concealed && !reach(node.anchor)?.targets.includes(target.id)) continue;
    // A cannon's minimum range applies to the closest pair of body cells.
    if (guide.minimum && enemy.some(q => origins.some(p =>
      Math.max(Math.abs(q.x - p.x), Math.abs(q.y - p.y)) < guide.minimum))) continue;
    if (!enemy.some(p => withinAttackGuide({...guide, origins}, p.x, p.y))) continue;
    if (node.cost < cost || node.path.length < steps) cells.length = 0;
    cost = node.cost;
    steps = node.path.length;
    cells.push(node.point);
  }
  return cells.length ? {cells, cost, steps} : null;
}

export function matchupAdvice(actor, target, battle, actions) {
  if (!present(actor) || !present(target) || actor.player_id === target.player_id || hidden(target)
      || !battle?.units?.some(u => u.id === actor.id) || !battle.units.some(u => u.id === target.id)
      || battle.winner || battle.pending_chain
      || battle.pending_damage_choice || battle.pending_respawn || !actions?.actions) return null;
  if (target.cannot_be_targeted) return danger('对方目前不能被直接指定为目标。');
  // A rider can be selectable even when the actual recipient is the mount.
  if (target.mounted_on_unit_id) return danger('对方正在乘骑。除非能直击骑手，否则普攻由坐骑承受。');
  const ward = trait(target, '技能后免伤', battle.field_effects);
  if (ward && actor.performed_active_skill) {
    const source = actor.is_summon || actor.is_clone ? actor.name : '我';
    return {...danger(source + '已用过主动技能。只要对方特性生效，这回合就伤不到对方了。'), ward};
  }
  if (target.physical_immunity) return danger(target.magic_immunity
    ? '对方现在无敌，通常能挡下普攻和技能。' : '对方有物免，普攻伤害通常会被挡下。');
  const attacks = actions.actions.filter(a => a.kind === 'attack' && a.attack_payload?.attack_variant !== 'allied_heal');
  const left = actions.attacks_left ?? actor.attacks_per_turn - actor.attacks_used;
  const blind = actor.statuses?.some(s => s.name === '致盲');
  const usable = attacks.filter(a => a.available && !(left < attackCost(a)) && !actor.cannot_attack
    && !(blind && actor.mana < 1));
  const basic = usable.find(ordinary);
  for (const action of usable) {
    const cells = directCells(action, target);
    if (cells.length) {
      const protectedTarget = ward || target.total_shields > 0 || target.dodge_charges > 0;
      if (!protectedTarget && ordinary(action) && (action.chain_speed ?? 1) < 2 && counterRisk(actor, target, battle)
          && Number.isFinite(target.stats.attack) && Number.isFinite(actor.stats?.defense)) {
        return {text:'贴身普攻要防格挡和反击。对方攻' + trimNumber(target.stats.attack)
          + '，' + actor.name + '守' + trimNumber(actor.stats.defense) + '。', cells, tone:'attack', priority:90};
      }
      return {text:attackText(action, actor, target, battle, ward), cells, tone:'attack', ward,
        priority:protectedTarget ? 91 : 64};
    }
  }
  const warning = ward ? wardWarning : '';
  const blocked = reason => ({...danger(reason + warning), ward});
  if (!usable.length) {
    if (!attacks.length) return null;
    const why = attacks.every(a => left < attackCost(a)) ? '普攻次数不足。' : '当前无法普攻。';
    return blocked(why);
  }
  const guide = attackGuide(basic);
  const reason = guide?.rejected?.[target.id];
  if (!reason) return ward ? blocked('') : null;
  const miss = reason === '目标超出普攻范围。' ? '超出射程' : reason === '目标不在普攻直线上。' ? '未对齐' : '';
  if (!miss) return blocked(reason);
  if (blind && actor.mana < 2) return blocked(miss + '。致盲时移动和普攻各需1魔，当前魔力不足。');
  const pos = firingPositions(actor, target, guide, actions, battle);
  if (!pos) return blocked(miss === '超出射程' ? '超出普攻射程（' + guide.reach + '格）。'
    : '普攻需横、竖或斜向对齐。');
  const price = pos.cost === pos.steps ? '' : '（耗' + pos.cost + '移动力）';
  return {tone:'move', ward, priority:ward ? 91 : 62, cells:pos.cells, text:miss + '。走' + pos.steps + '步' + price + '可进入普攻范围。'
    + (warning || '移动后再确认目标。')};
}
