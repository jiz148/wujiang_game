import { attackTip, placeTrainingTip } from './training-hints.js';
// Read only the public action and the target already resolved by the board.
// Do not run combat simulation or inspect another player's private reactions.
import { $ } from '../core/dom.js';
import { canInteract, selectedUnit, unitById, unitOccupiedCells, visibleUnitAt } from '../core/net.js';
import { state } from '../core/state.js';
import { attackTargetIdAtCell } from './room-api.js';
import { selectionPosition } from './selection-tools.js';
import { stagedAttackVariantCode, unitIsSelectableTarget } from './targeting.js';
import { battleTeamLabel } from './teams.js';
import { pointTotals, visibleEffects } from './unit-points.js';
import { peekSources, scrollSourceText } from './unit-sources.js';
import { fieldEffects, selectedAction, trimNumber, unitBoundsRelativeToStage } from './vfx.js';

export function panelDamage(attack, defense, rule) {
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
  const variant = stagedAttackVariantCode(action);
  if (variant) action = action.attackVariants?.find(item => item.code === variant) || action;
  const healing = action.preview?.allied_heal_target_ids?.includes(target.id)
    || action.attack_payload?.attack_variant === 'allied_heal';
  const cost = attackCostText(action, actor);
  const friendly = actor.player_id === target.player_id;
  const hp = Number.isFinite(target.hp) ? `血 ${trimNumber(target.hp)}` : '';
  const info = {cost, friendly, healing, name: target.name, hp, amount: '', note: ''};
  if (healing) return {...info, result: '普攻治疗', note: target.cannot_heal ? '目标无法恢复生命' : '治疗量按实际结算'};
  const defense = [];
  if (target.physical_immunity) defense.push(target.magic_immunity ? '无敌' : '物理免疫');
  if (target.total_shields > 0) defense.push(`护盾 ×${target.total_shields}`);
  if (target.dodge_charges > 0) defense.push(`闪避 ×${target.dodge_charges}`);
  const mounted = target.mounted_on_unit_id || target.ridden_by_unit_id || target.ridden_by_unit_ids?.length;
  const area = action.preview?.cell_targeted_attack || action.preview?.secondary_cells?.length
    || action.preview?.selection || actor.splash_radius > 0 || target.occupied_cells?.length > 1
    || target.body_cell_health?.length;
  const basic = action.code === 'attack' && (!action.attack_payload?.attack_variant || action.attack_payload.attack_variant === 'default');
  if (basic && !defense.length && !area && !mounted) {
    if (target.traits?.some(t => t.name === '赌徒不失血')) {
      return {...info, result:'受伤不扣血', note:'仍可触发受伤效果'};
    }
    if (actor.traits?.some(t => t.name === '赌徒普攻')) {
      return {...info, result:'概率伤害', note:'按攻击者当前的守判定'};
    }
  }
  const amount = basic && !area && !mounted && !defense.length
    ? panelDamage(actor.stats?.attack, target.stats?.defense, rule) : null;
  info.result = defense.length ? '有防御效果' : mounted ? '骑乘目标' : !basic ? action.name
    : area ? '按命中格结算' : amount === null ? '按效果结算' : '基础伤害';
  if (amount !== null) {
    info.conditional = [actor.skills, actor.traits, actor.statuses, target.skills, target.traits, target.statuses,
      fieldEffects()].some(rows => rows?.some(row => row.variable_damage));
    info.amount = amount > 0 && amount < 0.01 ? '<0.01' : trimNumber(amount);
    // Panel values precede reactions and mitigation. Never round a sliver
    // of remaining life down to zero.
    if (!info.conditional && hp && amount >= 0.01) {
      const left = Math.max(0, target.hp - amount);
      info.hpAfter = left;
      info.hp += ' → ' + (left > 0 && left < 0.01 ? '<0.01' : trimNumber(left));
    }
  }
  info.note = info.conditional ? '实际伤害受效果与连锁影响' : [...defense, '可能触发连锁'].join(' · ');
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
  // Leave the whole body (including a rider's mount) open for a second tap.
  const view = stage.getBoundingClientRect();
  const mount = target.mounted_on_unit_id && unitById(target.mounted_on_unit_id);
  const area = (mount?.position && !mount.banished && unitBoundsRelativeToStage(mount)) || bounds;
  const body = {left:view.left + area.left, top:view.top + area.top,
    right:view.left + area.right, bottom:view.top + area.bottom};
  // If both vertical slots are usable, leave room for the placement scorer
  // to choose the one away from the action bar without covering the target.
  const sideRoom = Math.max(area.left, width - area.right);
  const above = area.top;
  const below = height - area.bottom;
  const nearer = Math.min(above, below);
  const controls = $('selection-tools');
  const toolbar = controls?.offsetWidth && controls.getBoundingClientRect();
  const barOnLargerSide = toolbar && (below > above ? toolbar.top >= body.bottom : toolbar.bottom <= body.top);
  const verticalRoom = nearer >= 250 || (barOnLargerSide && nearer >= 128) ? nearer : Math.max(above, below);
  let limit = sideRoom >= card.offsetWidth + 16 ? height - 10 : verticalRoom - 16;
  // In a narrow column the forecast, controls and compact advice must
  // stack. Scroll the original skill text instead of covering the target.
  const advice = $('turn-advice');
  if (advice?.offsetWidth && width < card.offsetWidth + advice.offsetWidth + 24) {
    const footer = $('surrender-battle');
    const bottom = footer?.offsetWidth ? footer.getBoundingClientRect().top : view.bottom;
    const before = (toolbar && toolbar.bottom <= body.top ? toolbar.top : body.top) - view.top;
    const after = bottom - (toolbar && toolbar.top >= body.bottom ? toolbar.bottom : body.bottom);
    limit = Math.min(limit, Math.max(140, Math.max(before, after) - 2 * 11 - 94));
  }
  card.style.maxHeight = Math.min(height - 10, Math.max(110, limit)) + 'px';
  const pane = card.querySelector('.peek-sources');
  card.classList.toggle('is-tight', !!pane && limit < 225);
  const scroller = card.classList.contains('is-tight') ? card : pane;
  card.classList.toggle('has-more', !!scroller && scroller.scrollHeight > scroller.clientHeight + 1);
  const obstacles = [];
  for (const node of document.querySelectorAll('#selection-tools, #battle-right-rail, #surrender-battle, #bp-focus, #board .is-target, #board .is-selected')) {
    if (node.offsetWidth) obstacles.push({rect:node.getBoundingClientRect(), strong:!!node.id});
  }
  const pos = selectionPosition(view, body, card.offsetWidth, card.offsetHeight, obstacles, 11);
  card.style.left = Math.round(pos.left - view.left) + 'px';
  card.style.top = Math.round(pos.top - view.top) + 'px';
  const aim = state.hoveredBoardCell;
  const hit = aim && unitOccupiedCells(target).length > 1
    ? unitBoundsRelativeToStage({position:aim}) || bounds : bounds;
  focus.style.left = `${hit.left}px`;
  focus.style.top = `${hit.top}px`;
  focus.style.width = `${hit.width}px`;
  focus.style.height = `${hit.height}px`;
}

// Fold the public unit snapshot into the attack forecast. The regular peek
// card is hidden while aiming so the target stays clickable.
export function attackTargetSummary(target, room = state.room) {
  const stats = target.stats || {};
  const number = value => Number.isFinite(value) ? trimNumber(value) : '–';
  const maxMana = target.max_mana ?? stats.max_mana ?? target.base_stats?.mana;
  const mana = number(target.mana) + (target.unbounded_mana ? '/∞' : maxMana == null ? '' : '/' + number(maxMana));
  const seat = room?.seats?.find(s => s.player_id === target.owner_seat_id);
  const owner = [target.player_id && battleTeamLabel(target.player_id),
    seat?.name || (target.owner_seat_id && '席位 ' + target.owner_seat_id)].filter(Boolean).join(' · ');
  const effects = visibleEffects(target);
  const statuses = [];
  // Physical immunity, shields and dodges already appear in the damage note.
  if (target.magic_immunity && !target.physical_immunity) statuses.push('魔免');
  for (const effect of effects) {
    if (!effect.counter && effect.name) statuses.push(effect.name + (effect.count > 1 ? ' ×' + effect.count : ''));
  }
  for (const point of pointTotals(effects)) statuses.push((point.short || point.name) + ' ' + number(point.value));
  const unique = [...new Set(statuses)];
  const status = unique.slice(0, 2).join(' · ') + (unique.length > 2 ? ' +' + (unique.length - 2) : '');
  return {
    owner, status,
    metrics: [['攻', number(stats.attack)], ['守', number(stats.defense)], ['速', number(stats.speed)],
      ['范', number(stats.attack_range)], ['魔', mana]],
  };
}

// Use the public unit resolved by targeting (including mounted units), never
// look up a roster by name. Preserve the scroll position across room polls.
const sourceViews = new WeakMap();
function renderAttackSources(card, target) {
  const previous = sourceViews.get(card);
  const fields = rows => rows?.map(row => [row.name, row.source_text, row.source_fragment, row.description]);
  const key = JSON.stringify([target.id, target.raw_trait_text, target.trait_sources, target.raw_skill_text,
    fields(target.traits), fields(target.skills)]);
  if (previous?.key === key) return;
  const old = card.querySelector('.peek-sources');
  const top = previous?.id === target.id ? old?.scrollTop : 0;
  if (previous?.id !== target.id) card.scrollTop = 0;
  old?.remove();
  const pane = peekSources(target);
  if (pane) {
    card.append(pane);
    pane.scrollTop = top || 0;
  }
  sourceViews.set(card, {id:target.id, key});
}

export function scrollAttackPreview(event) {
  const card = $('attack-preview');
  if (!card || card.hidden || !state.hoveredUnitId || !state.selectedActionCode) return false;
  const cell = event.target?.closest?.('#board .cell, #board-pieces .board-piece');
  if (!cell || unitAt(cell)?.id !== state.hoveredUnitId) return false;
  return scrollSourceText(card.classList.contains('is-tight') ? card : card.querySelector('.peek-sources'), event);
}

export function paintAttackPreview(info, target) {
  const card = $('attack-preview');
  if (!card?.dataset) return;
  const focus = $('attack-focus');
  if (!info || !canInteract() || !target || state.screen !== 'battle') {
    card.hidden = focus.hidden = true;
    delete card.dataset.touch;
    return;
  }
  const summary = attackTargetSummary(target);
  const key = JSON.stringify([info, summary]);
  if (card.dataset.view !== key) {
    const tone = info.healing ? 'heal' : info.friendly ? 'friendly' : 'hostile';
    focus.dataset.tone = card.dataset.tone = tone;
    card.dataset.view = key;
    card.querySelector('.attack-preview__head span').textContent = info.friendly ? '己方' : '敌方';
    card.querySelector('strong').textContent = info.name;
    card.querySelector('small').textContent = info.hp;
    card.querySelector('.attack-preview__stats').replaceChildren(...summary.metrics.map(([label, value]) => {
      const metric = document.createElement('span');
      const amount = document.createElement('b');
      amount.textContent = value;
      metric.append(label + ' ', amount);
      return metric;
    }));
    const owner = document.createElement('span');
    owner.textContent = summary.owner;
    const status = document.createElement('span');
    status.textContent = summary.status;
    card.querySelector('.attack-preview__status').replaceChildren(owner, status);
    card.querySelector('.attack-preview__values b').textContent = info.amount
      ? (info.conditional ? '面板伤害 ' : '预计伤害 ') + info.amount : info.result;
    card.querySelector('.attack-preview__values span').textContent = info.cost;
    card.querySelector('.attack-preview__note').textContent = info.amount && !info.conditional
      ? `面板估算 · ${info.note}` : info.note;
  }
  renderAttackSources(card, target);
  placeTrainingTip(card, attackTip(selectedUnit(),target,info), card.querySelector('.peek-sources'));
  card.dataset.targetId = target.id;
  card.hidden = focus.hidden = false;
  placeAttackPreview();
}

function unitAt(cell) {
  if (!cell) return null;
  const {x, y, unitId} = cell.dataset;
  return unitId ? unitById(unitId) : visibleUnitAt(Number(x), Number(y));
}

// A rider's button and the square underneath can have different occupants.
// Keep the actual square as well: only part of a large body may be in reach.
export function setBoardHover(cell, pointer = null) {
  state.hoveredBoardCell = cell ? {x:Number(cell.dataset.x), y:Number(cell.dataset.y)} : null;
  state.hoveredUnitId = unitAt(cell)?.id || '';
  state.hoverPointer = pointer;
}

export function aimedAttackTarget(action, occupant, cell) {
  if (!cell || !occupant || action?.kind !== 'attack' || action.preview?.cell_targeted_attack) return null;
  // A poll can move the unit while a long press or keyboard focus is held.
  if (!unitOccupiedCells(occupant).some(p => p.x === cell.x && p.y === cell.y)) return null;
  const id = attackTargetIdAtCell(action, cell.x, cell.y, occupant);
  return id ? unitById(id) : null;
}

// Quick taps keep the board's normal click path. A long press inspects the
// target and consumes only that gesture, even if a poll replaced the cell.
export function bindAttackInspection(renderHover, readUnit) {
  const world = $('board-world');
  let press = null;
  let inspected = false;
  function cancelPress() {
    if (press) clearTimeout(press.timer);
    press = null;
  }
  function findTarget(cell) {
    if (!cell || !canInteract()) return null;
    const {x, y} = cell.dataset;
    return aimedAttackTarget(selectedAction(), unitAt(cell), {x:Number(x), y:Number(y)});
  }
  function inspect(cell) {
    setBoardHover(cell);
    renderHover();
  }
  document.addEventListener('pointerdown', event => {
    cancelPress();
    if (inspected && $('attack-preview')?.contains?.(event.target)) return;
    if (inspected) inspect(null);
    inspected = false;
    if (world.contains && !world.contains(event.target)) return;
    if (event.pointerType !== 'touch' || !event.isPrimary) return;
    const cell = event.target.closest?.('.cell, .board-piece');
    const target = unitAt(cell);
    if (!target) return;
    const actorId = state.selectedUnitId;
    const actionCode = state.selectedActionCode;
    press = {x:event.clientX, y:event.clientY, timer:setTimeout(() => {
      inspected = true;
      if (actorId !== state.selectedUnitId || actionCode !== state.selectedActionCode) return;
      const current = unitAt(cell);
      if (current?.id !== target.id || current.banished) return;
      // Preserve the attack forecast on a legal target. All other long
      // presses inspect, including when a skill or reaction is staged.
      if (findTarget(cell)) {
        inspect(cell);
        const card = $('attack-preview');
        if (card?.dataset && !card.hidden) card.dataset.touch = 'true';
      }
      else readUnit?.(current.id);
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
    const unit = unitAt(event.target.closest?.('.cell, .board-piece'));
    if (press || inspected || unit) event.preventDefault();
    if (unit && !press && !inspected) readUnit?.(unit.id);
  });
  // On a small screen the newly opened details can land under the finger.
  // The synthetic click may go to the drawer rather than the original cell.
  document.addEventListener('click', event => {
    if (inspected && event.detail) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
  world.addEventListener('focusin', event => {
    if (!event.target.matches(':focus-visible') || selectedAction()?.kind !== 'attack') return;
    const cell = event.target.closest?.('.cell, .board-piece');
    inspect(findTarget(cell) ? cell : null);
  });
  world.addEventListener('focusout', event => {
    if (event.relatedTarget && !world.contains(event.relatedTarget) && selectedAction()?.kind === 'attack') inspect(null);
  });
}
