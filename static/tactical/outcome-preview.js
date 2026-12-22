// Quote the acting player's current selection using only public data.
import { bundleFor, unitById } from '../core/net.js';
import { actionWithSkillDetails } from './action-readability.js';
import { attackCostText } from './attack-preview.js';
import { multiUnitSelection, skillPaymentOptions, stagedAttackVariantCode,
  stagedMultiTargetIds, stagedSkillPaymentCode } from './targeting.js';
import { fieldEffects, trimNumber } from './vfx.js';

function debit(label, balance, price) {
  if (!Number.isFinite(balance) || balance < price) return label + ' −' + trimNumber(price);
  return label + ' ' + trimNumber(balance) + ' → ' + trimNumber(balance - price);
}

function attackPrice(action, actor) {
  const variant = stagedAttackVariantCode(action);
  const attack = action.attackVariants?.find(item => item.code === variant) || action;
  const left = bundleFor(actor.id)?.actions?.attacks_left;
  const uses = attack.attack_use_cost;
  if (uses > 0 && Number.isFinite(left) && !actor.statuses?.some(s => s.name === '致盲')) {
    return debit('普攻', left, uses);
  }
  return attackCostText(attack, actor);
}

function uncertainPayment(unit) {
  return [unit.skills, unit.traits, unit.statuses].some(rows => rows?.some(row => row.variable_skill_payment));
}

function manaPrice(skill, actor, count) {
  const options = skillPaymentOptions(skill);
  if (options) {
    const selected = stagedSkillPaymentCode(skill);
    return options.find(o => o.code === selected)?.label || '';
  }
  const rate = skill.mana_cost_per_target;
  const price = Number.isFinite(rate) ? count * rate : skill.mana_cost;
  const free = skill.preview?.free_uses_remaining;
  if (price === 0 && free > 0) return debit('免费次数', free, 1);
  if (price === 0 && (skill.extra_turn_uses_available || skill.base_mana_cost > 0 && !skill.variable_mana_cost)) {
    return '本次免魔';
  }
  if (skill.variable_mana_cost && !Number.isFinite(rate) && free !== 0) {
    // An empty payload can underquote a distance, a mode, or an extra target.
    return skill.mana_cost_text?.includes('魔/目标') ? '按目标计费' : skill.mana_cost_text || '按选择计费';
  }
  if (!(price > 0)) return '';
  const payerId = skill.mana_payer_unit_id;
  const payer = payerId && payerId !== actor.id ? unitById(payerId) : actor;
  if (!payer || !Number.isFinite(payer.mana)) return '费 ' + trimNumber(price) + ' 魔';
  if (uncertainPayment(actor) || uncertainPayment(payer)) return '基础费用 ' + trimNumber(price) + ' 魔';
  if (fieldEffects().some(effect => effect.modifies_skill_cost)) return '场地可能影响魔费';
  return debit(payer === actor ? '魔' : payer.name + '代付魔', payer.mana, price);
}

function effectText(skill, actor, count) {
  const each = count > 1 ? count + ' 人各 ' : '';
  if (skill.temporary_shield_gain > 0) return each + '+' + skill.temporary_shield_gain + ' 临时盾';
  if (skill.shield_gain > 0) return each + '+' + skill.shield_gain + ' 护盾';
  if (skill.code === 'shield_bash') return '抵挡下次伤害';
  if (skill.code === 'block') return '下次受伤时守 +1';
  if (skill.code === 'red_charge') {
    const point = actor.status_effects?.find(e => e.counter?.name === '魔力点')?.counter;
    if (point?.limit > 0 && point.value >= point.limit) return '魔力点已满';
    return '魔力点 +1';
  }
  if (skill.extra_turn_uses_available) return '消耗额外次数';
  if (skill.max_uses_per_battle > 0) {
    const available = skill.max_uses_per_battle + (skill.additional_battle_uses || 0) - skill.uses_this_battle;
    if (available > 0) return debit('本场', available, 1) + ' 次';
  }
  const left = skill.max_uses_per_turn - skill.uses_this_turn;
  return left > 0 ? debit('本回合', left, 1) + ' 次' : '';
}

export function selectionOutcome(action, actor) {
  if (!actor || !action || action.available === false || action._copyWrapperCode || action._mimicSourceId
      || (action.unit_id && action.unit_id !== actor.id)) return null;
  if (action.kind === 'attack') return {cost:attackPrice(action, actor), effect:''};
  if (action.kind === 'reaction_action' && action.code === 'block') return {cost:'', effect:'下次受伤时守 +1'};
  if (action.kind !== 'skill') return null;
  if (skillPaymentOptions(action) && !stagedSkillPaymentCode(action)) return null;
  const skill = actionWithSkillDetails(action, actor);
  const ids = stagedMultiTargetIds(action);
  if (multiUnitSelection(action) && (!ids.length || ids.some(id => !action.preview.target_unit_ids?.includes(id)))) {
    return null;
  }
  const count = ids.length || 1;
  const mana = manaPrice(skill, actor, count);
  const points = skill.mana_point_cost > 0 ? debit('魔力点', actor.mana_points, skill.mana_point_cost) : '';
  const cost = [mana, points].filter(Boolean).join(' · ');
  const cloneTarget = skill.temporary_shield_gain && ids.some(id => unitById(id)?.is_clone);
  const effect = cloneTarget ? '分身可能消散' : effectText(skill, actor, count);
  return cost || effect ? {cost, effect} : null;
}
