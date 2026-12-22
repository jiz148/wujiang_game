// Hover is descriptive only. Never stage a path, select a target or change
// an action's payload while the player compares buttons.
import { $ } from '../core/dom.js';
import { state } from '../core/state.js';
import { canInteract, isDamageChoiceMode, isRespawnMode, selectedUnit, unitById,
  unitHasLargeFootprint, unitOccupiedCells, viewerTeamId } from '../core/net.js';
import { currentPreview, movePathSelection, moveReference, patternSelection,
  skillPaymentPending, stagedMovePath, unitIsSelectableTarget } from './targeting.js';
import { actionByCode, positionKey, positionsToSet } from './vfx.js';
import { enemyRange, moveReach, prepareMoveReach } from './move-reach.js';
import { attackGuide, withinAttackGuide } from './attack-guide.js';

function moveMarker(unit) {
  const offset = unitHasLargeFootprint(unit) ? moveReference(unit) : {x:0, y:0};
  return stop => positionKey({x:stop.x + offset.x, y:stop.y + offset.y});
}

// Only movement stops influence placement. An unselected skill's range
// can span the board, and hovering a button must never move it.
export function wheelAvoidCells(actions, unit) {
  const stops = new Set();
  for (const action of actions) {
    if (action.available === false || !movePathSelection(action)) continue;
    const keyFor = moveMarker(unit);
    for (const cell of action.preview.cells || []) stops.add(keyFor(cell));
  }
  return stops;
}

function moveAim(action, unit) {
  // The server has already applied terrain costs, movement restrictions and
  // boarding rules. The highlighted squares are stops, not all transit steps.
  const keyFor = moveMarker(unit);
  const cells = new Set();
  const risks = new Set();
  const reach = prepareMoveReach(unit);
  for (const stop of action.preview.cells || []) {
    const key = keyFor(stop);
    cells.add(key);
    if (reach?.(stop)?.threats.length) risks.add(key);
  }
  const hint = cells.size ? '可达 ' + cells.size + ' 格' : '暂无可停留的位置';
  return {cells, risks, tone:'move', hint};
}

export function actionAim(action, unit) {
  if (!unit?.position || !action?.preview || action.available === false || state.selectedActionCode
      || state.aiPreview || isDamageChoiceMode() || isRespawnMode()) return null;
  if (movePathSelection(action)) return moveAim(action, unit);
  const raw = action.preview;
  const mode = raw.selection?.mode;
  if (skillPaymentPending(action)) return null;
  // The public union for branched actions describes potential coverage.
  // It must not look like one cast hits every highlighted square.
  if (mode === 'direction_only' || mode === 'choice_pattern') {
    const directed = mode === 'direction_only';
    const options = directed ? raw.selection.directions : raw.selection.choices;
    if (!options?.length || !raw.cells?.length) return null;
    let cells = positionsToSet(raw.cells);
    if (action.kind === 'attack' && !raw.cell_targeted_attack && raw.target_unit_ids?.length) {
      const visible = raw.target_unit_ids.map(id => unitById(id)).filter(unitIsSelectableTarget);
      cells = new Set(visible.flatMap(unit => unitOccupiedCells(unit)).map(positionKey)
        .filter(key => cells.has(key)));
    }
    const hint = directed ? '各方向范围 · 选方向后确定' : '各方案范围 · 选择后确定';
    return cells.size ? {cells, tone:'effect', hint} : null;
  }

  const preview = currentPreview(action);
  const fixed = raw.requires_target === false && action.kind !== 'attack' && action.kind !== 'move';
  const byUnit = !fixed && !raw.cell_targeted_attack && action.target_mode !== 'cell'
    && !patternSelection(action) && (action.kind === 'attack' || preview.targetIds.size
      || (!mode && ['ally','enemy','unit'].includes(action.target_mode)));
  let cells = preview.cellKeys;
  let count = 0;
  if (byUnit) {
    cells = new Set();
    for (const id of preview.targetIds) {
      const target = unitById(id);
      if (!target?.position || target.destroyed || target.alive === false || !unitIsSelectableTarget(target)) continue;
      const keys = unitOccupiedCells(target).map(positionKey)
        .filter(key => !preview.cellKeys.size || preview.cellKeys.has(key));
      if (keys.length) count++;
      for (const key of keys) cells.add(key);
    }
  }
  if (!cells.size) {
    return byUnit && action.kind === 'attack' ? {cells, hint:'当前没有可选目标'} : null;
  }
  const tone = fixed ? 'effect' : action.kind === 'attack' ? 'attack' : 'skill';
  const hint = fixed ? '效果范围' : byUnit ? '可选 ' + count + ' 个目标'
    : patternSelection(action)?.ordered || mode === 'skill_path' ? '可选起点' : '可选 ' + cells.size + ' 格';
  return {cells, tone, hint};
}

let checkingRange = false;

export function paintEnemyRange() {
  if (!checkingRange) return;
  const range = state.screen === 'battle' && !state.battle?.winner && !state.battle?.pending_chain
    ? enemyRange(viewerTeamId()) : new Set();
  for (const cell of $('board').querySelectorAll('.cell')) {
    cell.toggleAttribute('data-threat', range.has(cell.dataset.x + ',' + cell.dataset.y));
  }
}

export function bindEnemyRange() {
  const clear = () => {
    if (!checkingRange) return;
    checkingRange = false;
    for (const node of $('board').querySelectorAll('[data-threat]')) node.removeAttribute('data-threat');
  };
  window.addEventListener('keydown', event => {
    if (event.key !== 'Shift') return clear();
    if (event.repeat || event.ctrlKey || event.altKey || event.metaKey || state.screen !== 'battle'
        || !state.battle || state.battle.winner || state.battle.pending_chain
        || event.target?.closest?.('input,textarea,select,[contenteditable=true]')) return;
    checkingRange = true;
    paintEnemyRange();
  });
  window.addEventListener('keyup', event => { if (event.key === 'Shift') clear(); });
  window.addEventListener('blur', clear);
  document.addEventListener('visibilitychange', clear);
}

let responseButton = null;
export function bindResponseAim(button) {
  const show = () => {
    responseButton = button;
    paintAim(null);
  };
  const hide = () => {
    if (responseButton !== button) return;
    responseButton = null;
    paintAim(null);
  };
  button.addEventListener('pointerenter', e => { if (e.pointerType !== 'touch') show(); });
  button.addEventListener('focus', () => { if (button.matches(':focus-visible')) show(); });
  button.addEventListener('pointerleave', hide);
  button.addEventListener('blur', hide);
  button.addEventListener('click', hide);
}

let painted = [];
export function paintAim(action) {
  for (const node of painted) {
    node.removeAttribute('data-aim');
    node.removeAttribute('data-attack-reach');
    node.removeAttribute('data-risk');
  }
  painted = [];
  if (responseButton && !responseButton.offsetWidth) responseButton = null;
  if (!action && responseButton) action = actionByCode(responseButton.dataset.reaction);
  if (!action || !canInteract()) return null;
  const board = $('board');
  if (!board?.querySelectorAll) return null;
  const aim = actionAim(action, selectedUnit());
  if (!aim) return null;
  const guide = attackGuide(action);
  for (const cell of board.querySelectorAll('.cell')) {
    const key = cell.dataset.x + ',' + cell.dataset.y;
    if (!aim.cells.has(key)) {
      if (withinAttackGuide(guide, Number(cell.dataset.x), Number(cell.dataset.y))) {
        cell.dataset.attackReach = '';
        painted.push(cell);
      }
      continue;
    }
    cell.dataset.aim = aim.tone;
    if (aim.risks?.has(key)) cell.dataset.risk = '';
    painted.push(cell);
  }
  return aim;
}

// Reuse the existing confirmation strip. The actor and all enemy rings stay
// where they are, including when the same enemy can both hit and be hit.
export function showMoveReach(action, outcome) {
  const pieces = $('board-world');
  for (const piece of pieces.querySelectorAll('[data-reach]')) piece.removeAttribute('data-reach');
  if (!movePathSelection(action)) return;
  const stop = stagedMovePath(action).at(-1);
  if (!stop || !action.preview.cells?.some(p => p.x === stop.x && p.y === stop.y)) return;
  const reach = moveReach(selectedUnit(), stop);
  if (!reach || !(reach.targets.length || reach.threats.length)) return;
  for (const piece of pieces.querySelectorAll('.board-piece[data-unit-id]')) {
    const id = piece.dataset.unitId;
    const target = reach.targets.includes(id);
    const threat = reach.threats.includes(id);
    if (target || threat) piece.dataset.reach = target && threat ? 'both' : target ? 'target' : 'threat';
  }
  const count = (cls, text) => {
    const label = document.createElement('span');
    label.className = cls;
    label.textContent = text;
    outcome.append(label);
  };
  count('reach-key', '普攻射程');
  if (reach.targets.length) count('reach-target', '可攻 ' + reach.targets.length);
  if (reach.threats.length) count('reach-threat', '受威胁 ' + reach.threats.length);
}
