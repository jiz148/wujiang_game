// Read only the public action and the target already resolved by the board.
// Do not run combat simulation or inspect another player's private reactions.
import { $ } from '../core/dom.js';
import { canInteract, unitById, visibleUnitAt } from '../core/net.js';
import { state } from '../core/state.js';
import { currentPreview, unitIsSelectableTarget } from './targeting.js';
import { selectedAction, trimNumber, unitBoundsRelativeToStage } from './vfx.js';

function panelDamage(attack, defense, rule) {
  if (!Number.isFinite(attack) || !Number.isFinite(defense)) return null;
  if (rule !== 'summary' && rule !== 'spreadsheet') return null;
  if (attack <= 0) return 0;
  if (attack > defense) return 1;
  const gap = defense - attack;
  return rule === 'spreadsheet' ? 1 / Math.max(gap * 2, 1) : 2 ** -Math.max(gap + 1, 1);
}

export function attackCostText(action, actor) {
  const count = action.attack_use_cost ?? action.attack_payload?.attack_cost
    ?? (action.code === 'attack' || action.code === 'allied_heal_attack' ? 1 : null);
  const uses = count === 0 ? '不占攻击次数' : Number.isFinite(count) ? `${count} 次普攻` : '见行动说明';
  return actor?.statuses?.some(status => status.name === '致盲') ? `${uses} + 1 魔` : uses;
}

export function describeAttack(action, actor, target, rule = 'summary') {
  if (!actor || !target?.position || target.alive === false || target.destroyed || !unitIsSelectableTarget(target)) return null;
  const healing = action.preview?.allied_heal_target_ids?.includes(target.id)
    || action.attack_payload?.attack_variant === 'allied_heal';
  const cost = attackCostText(action, actor);
  const friendly = actor.player_id === target.player_id;
  const hp = Number.isFinite(target.hp) ? `血 ${trimNumber(target.hp)}` : '';
  const info = {cost, friendly, healing, name: target.name, hp, amount: '', note: ''};
  if (healing) return {...info, result: '普攻治疗', note: target.cannot_heal ? '目标无法恢复生命' : '治疗量按实际结算'};
  const defense = [];
  if (target.physical_immunity) defense.push('物理免疫');
  if (target.total_shields > 0) defense.push(`护盾 ×${target.total_shields}`);
  if (target.dodge_charges > 0) defense.push(`闪避 ×${target.dodge_charges}`);
  const mounted = target.mounted_on_unit_id || target.ridden_by_unit_id || target.ridden_by_unit_ids?.length;
  const area = action.preview?.cell_targeted_attack || action.preview?.secondary_cells?.length
    || action.preview?.selection || actor.splash_radius > 0 || target.occupied_cells?.length > 1
    || target.body_cell_health?.length;
  const basic = action.code === 'attack' && (!action.attack_payload?.attack_variant || action.attack_payload.attack_variant === 'default');
  const amount = basic && !area && !mounted && !defense.length
    ? panelDamage(actor.stats?.attack, target.stats?.defense, rule) : null;
  info.result = defense.length ? '有防御效果' : mounted ? '骑乘目标' : !basic ? action.name
    : area ? '按命中格结算' : amount === null ? '按效果结算' : '基础伤害';
  if (amount !== null) info.amount = amount > 0 && amount < 0.01 ? '<0.01' : trimNumber(amount);
  info.note = [...defense, '可能触发连锁'].join(' · ');
  return info;
}

// The board is transformed by the camera. These two siblings stay at screen
// scale, so both the numbers and the target corners remain legible when zoomed.
export function placeAttackPreview() {
  const card = $('attack-preview');
  if (!card || card.hidden || !card.dataset?.targetId) return;
  const stage = $('board-stage');
  const focus = $('attack-focus');
  const target = unitById(card.dataset.targetId);
  const bounds = target?.position && unitBoundsRelativeToStage(target);
  const width = stage.clientWidth;
  const height = stage.clientHeight;
  if (!bounds || bounds.right < 0 || bounds.left > width || bounds.bottom < 0 || bounds.top > height) {
    card.hidden = focus.hidden = true;
    return;
  }
  const w = card.offsetWidth;
  const h = card.offsetHeight;
  const gap = 11;
  const cx = (bounds.left + bounds.right) / 2;
  const cy = (bounds.top + bounds.bottom) / 2;
  const clamp = (value, max) => Math.max(5, Math.min(max - 5, value));
  let x = cx - w / 2;
  let y = bounds.top - gap - h;
  if (y < 5) {
    if (bounds.bottom + gap + h <= height - 5) y = bounds.bottom + gap;
    else {
      x = cx < width / 2 ? bounds.right + gap : bounds.left - gap - w;
      y = cy - h / 2;
    }
  }
  card.style.left = `${Math.round(clamp(x, width - w))}px`;
  card.style.top = `${Math.round(clamp(y, height - h))}px`;
  focus.style.left = `${bounds.left}px`;
  focus.style.top = `${bounds.top}px`;
  focus.style.width = `${bounds.width}px`;
  focus.style.height = `${bounds.height}px`;
}

export function paintAttackPreview(info, target) {
  const card = $('attack-preview');
  if (!card?.dataset) return;
  const focus = $('attack-focus');
  if (!info || !canInteract() || !target || state.screen !== 'battle') {
    card.hidden = focus.hidden = true;
    return;
  }
  const key = JSON.stringify(info);
  if (card.dataset.view !== key) {
    const tone = info.healing ? 'heal' : info.friendly ? 'friendly' : 'hostile';
    focus.dataset.tone = card.dataset.tone = tone;
    card.dataset.view = key;
    card.querySelector('.attack-preview__head span').textContent = info.friendly ? '己方' : '敌方';
    card.querySelector('strong').textContent = info.name;
    card.querySelector('small').textContent = info.hp;
    card.querySelector('b').textContent = info.amount ? `伤害 ${info.amount}` : info.result;
    card.querySelector('.attack-preview__values span').textContent = info.cost;
    card.querySelector('.attack-preview__note').textContent = info.amount
      ? `面板估算 · ${info.note}` : info.note;
  }
  card.dataset.targetId = target.id;
  card.hidden = focus.hidden = false;
  placeAttackPreview();
}

// Quick taps keep the board's normal click path. A long press inspects the
// target and consumes only that gesture, even if a poll replaced the cell.
export function bindAttackInspection(renderHover) {
  const world = $('board-world');
  let press = null;
  let inspected = false;
  function cancelPress() {
    if (press) clearTimeout(press.timer);
    press = null;
  }
  function findTarget(node) {
    const action = selectedAction();
    if (!canInteract() || action?.kind !== 'attack' || action.preview?.cell_targeted_attack) return null;
    const cell = node.closest?.('.cell, .board-piece');
    if (!cell) return null;
    const {x, y, unitId} = cell.dataset;
    const unit = unitId ? unitById(unitId) : visibleUnitAt(Number(x), Number(y));
    const preview = currentPreview();
    return unit && preview.targetIds.has(unit.id) && unitIsSelectableTarget(unit)
      && (!preview.cellKeys.size || preview.cellKeys.has(`${x},${y}`)) ? unit : null;
  }
  function inspect(unit) {
    state.hoveredUnitId = unit?.id || '';
    state.hoverPointer = null;
    renderHover();
  }
  world.addEventListener('pointerdown', event => {
    cancelPress();
    if (inspected) inspect(null);
    inspected = false;
    if (event.pointerType !== 'touch' || !event.isPrimary) return;
    const target = findTarget(event.target);
    if (!target) return;
    const actorId = state.selectedUnitId;
    const actionCode = state.selectedActionCode;
    press = {x:event.clientX, y:event.clientY, timer:setTimeout(() => {
      inspected = true;
      if (actorId !== state.selectedUnitId || actionCode !== state.selectedActionCode) return;
      const current = findTarget(event.target);
      if (current?.id === target.id) inspect(current);
    }, 320)};
  }, true);
  world.addEventListener('pointermove', event => {
    if (press && Math.hypot(event.clientX - press.x, event.clientY - press.y) > 10) {
      inspected = true;
      cancelPress();
    }
  }, true);
  document.addEventListener('pointerup', cancelPress, true);
  document.addEventListener('pointercancel', cancelPress, true);
  world.addEventListener('contextmenu', event => {
    if (press || inspected) event.preventDefault();
  });
  world.addEventListener('click', event => {
    if (inspected && event.detail) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
  world.addEventListener('focusin', event => {
    if (!event.target.matches(':focus-visible') || selectedAction()?.kind !== 'attack') return;
    inspect(findTarget(event.target));
  });
  world.addEventListener('focusout', event => {
    if (event.relatedTarget && !world.contains(event.relatedTarget) && selectedAction()?.kind === 'attack') inspect(null);
  });
}
