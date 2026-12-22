// Pointer and keyboard interaction on the battle board.
import { $ } from '../core/dom.js';
import { boardChoice } from './board-choices.js';
import { attachmentHost, setStagedBackstepTargetId, stagedBackstepTargetId, unitsAtCell } from '../core/net.js';
import { directionOnlySelection, selectGrowthCell, skillPaymentOnly, skillPaymentPending, skillTargetAtCell } from '../tactical/targeting.js';
import { backstepFollowUpTargetIds, canInteract, currentRespawnPrompt, inspectBoardUnit, isChainMode, isDamageChoiceMode, isRespawnMode, setStagedBackstepRetreatCell, stagedBackstepRetreatCell, unitById } from '../core/net.js';
import { render } from '../core/render.js';
import { state, ui } from '../core/state.js';
import { keyboardHelpIsOpen, syncModalIsolation } from '../core/ui.js';
import { closeProfileModal, profileModalVisible } from '../platform/auth.js';
import { attackTargetIdAtCell, completeTutorialUnitSelection, performAction } from '../tactical/room-api.js';
import { explainInvalidBoardChoice } from './selection-tools.js';
import { pathRejectReason, selectionBrush } from './selection-brush.js';
import { attackMissReason } from './attack-guide.js';
import { clearActionSelection } from '../tactical/session.js';
import { actionNeedsTarget, attackChoicePatternSelection, bodyDirectionSelection, cellDirectionSelection, crowFormationSelection, currentPreview, movePathAnchorForClickedCell, movePathIndexForClickedCell, movePathSelection, multiUnitSelection, nextSkillPathCells, nextUnitPathCells, optionSelection, patternSelection, patternSelectionIsOrdered, reviveSelectionCells, reviveUnitCellSelection, sameCell, setStagedBodyCells, setStagedCellDirectionCell, setStagedCrowFormationRavenIds, setStagedCrowFormationTargetId, setStagedMovePath, setStagedMultiTargetIds, setStagedOptionTargetId, setStagedPatternCells, setStagedReviveCell, setStagedSkillPath, setStagedStatCells, setStagedUnitCellsPlacements, setStagedUnitCellsTargetId, setStagedUnitDirectionTargetId, setStagedUnitPath, setStagedUnitPathTargetId, skillPathSelection, stagedAttackActionPayload, stagedBodyCells, stagedCrowFormationRavenIds, stagedCrowFormationTargetId, stagedMovePath, stagedMultiTargetIds, stagedPatternCells, stagedPatternChoiceCode, stagedReviveCell, stagedReviveUnitId, stagedSkillPath, stagedStatCells, stagedUnitCellsPlacements, stagedUnitCellsTargetId, stagedUnitPath, stagedUnitPathTargetId, statCellRequired, statCellSelection, unitCellsSelection, unitDirectionSelection, unitIsSelectableTarget, unitPathSelection } from '../tactical/targeting.js';
import { positionKey, positionsToSet, selectedAction, targetIdsToSet } from '../tactical/vfx.js';

export function onBoardClick(x, y, occupant) {
  const reject = text => explainInvalidBoardChoice({x, y}, text);
  if (isDamageChoiceMode()) {
    const prompt = state.battle.pending_damage_choice;
    const key = positionKey({ x, y });
    const placement = canInteract() && boardChoice(prompt);
    const options = placement?.cells?.get(key);
    if (options?.length === 1) {
      performAction({ type: "damage_choice", unit_id: prompt.unit_id, target_unit_id: options[0].value });
      return;
    }
    if (options?.length > 1) {
      // Several eligible units may share a destination. Ask only for this tie.
      state.stagedPayload = { choiceCell: key };
      render();
      return;
    }
    if (placement?.cells?.size) return reject("请选择高亮格");
    inspectBoardUnit(occupant);
    render();
    return;
  }
  if (!canInteract()) {
    clearActionSelection();
    inspectBoardUnit(occupant);
    render();
    return;
  }
  const preview = currentPreview();
  const action = selectedAction();
  const key = positionKey({ x, y });
  // Keep explicit, targetable attachments (e.g. a flying dart) distinct.
  // An untargetable binding must not steal its host's valid target id.
  if (action && occupant && preview.targetIds.size && !preview.targetIds.has(occupant.id)) {
    const host = attachmentHost(occupant);
    if (host && preview.targetIds.has(host.id)) occupant = host;
    if (action.kind === "skill" && (occupant.mounted_on_unit_id || occupant.ridden_by_unit_id)) {
      occupant = skillTargetAtCell(action, preview.targetIds, occupant, unitsAtCell(x, y));
    }
  }
  let canUseCell = preview.cellKeys.has(key);
  let canUseUnit = occupant ? preview.targetIds.has(occupant.id) : false;
  const usesStructuredSelection = Boolean(
    action && (
      movePathSelection(action)
      || skillPathSelection(action)
      || unitPathSelection(action)
      || patternSelection(action)
      || multiUnitSelection(action)
      || unitCellsSelection(action)
      || crowFormationSelection(action)
      || unitDirectionSelection(action)
      || cellDirectionSelection(action)
      || directionOnlySelection(action)
      || statCellSelection(action)
      || optionSelection(action)
      || bodyDirectionSelection(action)
      || reviveUnitCellSelection(action)
      || action.preview?.destinations_by_target
      || (isChainMode() && action.code === "backstep_shot")
    ),
  );

  if (action && !canUseCell && !canUseUnit && !usesStructuredSelection) {
    const rawCellKeys = positionsToSet(action.preview?.cells || []);
    const rawTargetIds = targetIdsToSet(action.preview?.target_unit_ids || []);
    canUseCell = rawCellKeys.has(key);
    canUseUnit = occupant ? rawTargetIds.has(occupant.id) : false;
  }

  if (
    action
    && occupant
    && preview.cellKeys.size
    && preview.targetIds.size
    && action.preview?.requires_target
    && action.target_mode !== "cell"
  ) {
    canUseUnit = canUseUnit && preview.cellKeys.has(key);
  }

  if (isRespawnMode()) {
    const prompt = currentRespawnPrompt();
    if (!prompt) return;
    if (!canUseCell) return reject("请选择高亮重返格");
    performAction({
      type: "respawn_select",
      unit_id: prompt.unit_id,
      x,
      y,
    });
    return;
  }

  if (!state.selectedActionCode) {
    inspectBoardUnit(occupant, {adoptIfControllable: !isChainMode(),
      openInfo: state.room?.tutorial?.step_id !== "select_unit" || !state.room.tutorial.lesson_id});
    clearActionSelection();
    if (occupant) completeTutorialUnitSelection(occupant.id);
    render();
    return;
  }

  if (action?.code === "ancient_fusion") {
    if (occupant) inspectBoardUnit(occupant, { openInfo: false });
    render();
    return;
  }

  if (preview.growth && optionSelection(action)) {
    if (selectGrowthCell(preview.growth, key)) render();
    else reject("请点高亮格选择扩张方向");
    return;
  }
  if (occupant && !preview.largeMove) inspectBoardUnit(occupant, { openInfo: false });

  if (!action) {
    clearActionSelection();
    render();
    return;
  }
  if (skillPaymentPending(action)) return reject("请先选择支付方式");
  if (skillPaymentOnly(action)) return;

  if (action.code === "backstep_shot" && isChainMode()) {
    const retreatCell = stagedBackstepRetreatCell(action);
    if (!retreatCell) {
      if (!canUseCell) return reject("请选择高亮撤步格");
      setStagedBackstepRetreatCell({ x, y });
      render();
      return;
    }
    if (sameCell(retreatCell, { x, y })) {
      setStagedBackstepRetreatCell(null);
      render();
      return;
    }
    const followUpTargetIds = backstepFollowUpTargetIds(action, retreatCell)
      .filter((id) => unitIsSelectableTarget(unitById(id)));
    if (!(occupant && followUpTargetIds.includes(occupant.id) && canUseUnit)) {
      return reject(followUpTargetIds.length ? "请点高亮目标反击" : "此处无法反击，可只撤步");
    }
    setStagedBackstepTargetId(stagedBackstepTargetId(action) === occupant.id ? "" : occupant.id);
    render();
    return;
  }

  if (movePathSelection(action)) {
    const chosenPath = stagedMovePath(action);
    const clickedCell = { x, y };
    const route = preview.moveRoutes?.get(key);
    if (route) {
      setStagedMovePath(route.path);
      render();
      return;
    }
    const spent = preview.moveSpent ?? chosenPath.length;
    if (preview.largeMove && !canUseCell) {
      if (spent >= preview.largeMove.max) return reject("已走满步数，可撤回");
      if (chosenPath.length && !preview.largeMove.canStop) return reject("此处不能停留，请继续移动");
      return reject(preview.largeMove.steps.length ? "请点亮格寻路或按箭头逐格移动" : "此处没有可选方向");
    }
    const nextAnchor = movePathAnchorForClickedCell(action, clickedCell, chosenPath);
    if (nextAnchor) {
      setStagedMovePath([...chosenPath, nextAnchor]);
      render();
      return;
    }
    const existingIndex = movePathIndexForClickedCell(action, clickedCell, chosenPath);
    if (existingIndex >= 0) {
      setStagedMovePath(chosenPath.slice(0, existingIndex));
      render();
      return;
    }
    return reject(spent >= movePathSelection(action).max_steps
      ? "已走满步数，可撤回" : "此处不可达，点亮格寻路或逐步移动");
  }

  if (skillPathSelection(action)) {
    const chosen = stagedSkillPath(action);
    const cell = { x, y };
    if (nextSkillPathCells(action, chosen).some((entry) => sameCell(entry, cell))) {
      setStagedSkillPath([...chosen, cell]);
    } else {
      const index = chosen.findIndex((entry) => sameCell(entry, cell));
      if (index >= 0) setStagedSkillPath(chosen.slice(0, index));
      else return reject(pathRejectReason(selectionBrush(action), chosen, cell));
    }
    render();
    return;
  }

  if (unitPathSelection(action)) {
    if (occupant && (action.preview?.target_unit_ids || []).includes(occupant.id)
      && (!stagedUnitPathTargetId(action) || !preview.cellKeys.has(key))) {
      setStagedUnitPathTargetId(occupant.id);
      render();
      return;
    }
    const chosen = stagedUnitPath(action);
    const next = nextUnitPathCells(action, chosen);
    const cell = { x, y };
    if (next.some((entry) => sameCell(entry, cell))) {
      setStagedUnitPath([...chosen, cell]);
    } else {
      const index = chosen.findIndex((entry) => sameCell(entry, cell));
      if (index >= 0) setStagedUnitPath(chosen.slice(0, index));
      else if (!stagedUnitPathTargetId(action)) return reject("请先选择高亮目标");
      else return reject(pathRejectReason(selectionBrush(action), chosen, cell));
    }
    render();
    return;
  }

  if (attackChoicePatternSelection(action)) {
    const choiceCode = stagedPatternChoiceCode(action);
    if (!choiceCode) return reject("请先选择攻击方式");
    if (!canUseCell && !canUseUnit) return reject("请选择高亮攻击目标");
    const targetUnitId = attackTargetIdAtCell(action, x, y, occupant);
    if (!targetUnitId) return reject("此格没有可选目标");
    performAction({
      type: "attack",
      unit_id: state.selectedUnitId,
      target_unit_id: targetUnitId,
      x,
      y,
      ...stagedAttackActionPayload(action),
    });
    return;
  }

  if (patternSelection(action)) {
    const chosenCells = stagedPatternCells(action);
    const existingIndex = chosenCells.findIndex((cell) => sameCell(cell, { x, y }));
    if (existingIndex >= 0) {
      setStagedPatternCells(
        patternSelectionIsOrdered(action)
          ? chosenCells.slice(0, existingIndex)
          : chosenCells.filter((cell) => !sameCell(cell, { x, y })),
      );
      render();
      return;
    }
    if (!canUseCell) return reject(preview.cellKeys.size ? "请选择高亮格" : "此处不能继续选格");
    setStagedPatternCells([...chosenCells, { x, y }]);
    render();
    return;
  }

  if (multiUnitSelection(action)) {
    const chosenIds = stagedMultiTargetIds(action);
    const maxTargets = Number(multiUnitSelection(action)?.max_targets || chosenIds.length + 1);
    if (occupant && canUseUnit && chosenIds.includes(occupant.id)) {
      setStagedMultiTargetIds(chosenIds.filter((id) => id !== occupant.id));
    } else {
      if (chosenIds.length >= maxTargets) return reject("最多选择 " + maxTargets + " 名目标");
      if (!(occupant && canUseUnit)) return reject("请选择高亮目标");
      setStagedMultiTargetIds([...chosenIds, occupant.id]);
    }
    render();
    return;
  }

  if (unitCellsSelection(action)) {
    const placements = stagedUnitCellsPlacements(action);
    if (occupant && canUseUnit) {
      setStagedUnitCellsTargetId(occupant.id);
      render();
      return;
    }
    const maxTargets = Number(unitCellsSelection(action).max_targets || 1);
    if (placements.length >= maxTargets) return reject("最多放置 " + maxTargets + " 名单位");
    if (!stagedUnitCellsTargetId(action)) return reject("请先选择单位");
    if (!canUseCell) return reject("请选择高亮落点");
    setStagedUnitCellsPlacements([...placements, { id: stagedUnitCellsTargetId(action), x, y }]);
    render();
    return;
  }

  if (crowFormationSelection(action)) {
    const target = stagedCrowFormationTargetId(action);
    if (!(occupant && canUseUnit)) return reject(target ? "请选择高亮单位" : "请先选择高亮目标");
    if (!target) {
      if (!(action.preview?.target_unit_ids || []).includes(occupant.id)) return reject("请先选择高亮目标");
      setStagedCrowFormationTargetId(occupant.id);
    } else if (occupant.id === target) {
      setStagedCrowFormationTargetId("");
    } else {
      const available = action.preview?.raven_ids_by_target?.[target] || [];
      if (!available.includes(occupant.id)) return reject("请选择高亮单位");
      const chosen = stagedCrowFormationRavenIds(action);
      if (chosen.includes(occupant.id)) {
        setStagedCrowFormationRavenIds(chosen.filter((id) => id !== occupant.id));
      } else if (chosen.length < Number(crowFormationSelection(action).count)) {
        setStagedCrowFormationRavenIds([...chosen, occupant.id]);
      } else return reject("已选满，请先取消一个单位");
    }
    render();
    return;
  }

  if (unitDirectionSelection(action)) {
    if (!(occupant && canUseUnit)) return reject("请选择高亮目标");
    setStagedUnitDirectionTargetId(occupant.id);
    render();
    return;
  }

  if (optionSelection(action)) {
    if (!optionSelection(action).requires_unit) return;
    if (!(occupant && canUseUnit)) return reject("请选择高亮目标");
    setStagedOptionTargetId(occupant.id, action);
    render();
    return;
  }

  if (statCellSelection(action)) {
    const chosenCells = stagedStatCells(action);
    const existingIndex = chosenCells.findIndex((cell) => sameCell(cell, { x, y }));
    if (existingIndex >= 0) {
      setStagedStatCells(chosenCells.filter((cell) => !sameCell(cell, { x, y })));
      render();
      return;
    }
    if (chosenCells.length >= statCellRequired(action)) return reject("已选满，请先取消一格");
    if (!canUseCell) return reject("请选择高亮格");
    setStagedStatCells([...chosenCells, { x, y }]);
    render();
    return;
  }

  if (bodyDirectionSelection(action)) {
    const bodyKeys = positionsToSet(action.preview?.cells || []);
    if (!bodyKeys.has(key)) return reject("请选择高亮身体格");
    const chosenCells = stagedBodyCells(action);
    const existingIndex = chosenCells.findIndex((cell) => sameCell(cell, { x, y }));
    if (existingIndex >= 0) {
      setStagedBodyCells(chosenCells.filter((cell) => !sameCell(cell, { x, y })));
    } else {
      setStagedBodyCells([...chosenCells, { x, y }]);
    }
    render();
    return;
  }

  if (reviveUnitCellSelection(action)) {
    if (!stagedReviveUnitId(action)) return reject("请先选择复活单位");
    if (!positionsToSet(reviveSelectionCells(action)).has(key)) return reject("请选择高亮复活格");
    const selectedCell = stagedReviveCell(action);
    setStagedReviveCell(selectedCell && sameCell(selectedCell, { x, y }) ? null : { x, y });
    render();
    return;
  }

  if (cellDirectionSelection(action)) {
    if (!canUseCell) return reject("请选择高亮格");
    setStagedCellDirectionCell({ x, y });
    render();
    return;
  }

  if (directionOnlySelection(action)) return reject("请在方向盘选择方向");

  const targetHint = preview.targetIds.size ? "请选择高亮目标" : preview.cellKeys.size ? "请选择高亮格" : "此处不可选";

  if (isChainMode()) {
    if (!actionNeedsTarget(action)) return;
    if (!canUseCell && !canUseUnit) return reject(targetHint);
    const chainTarget = {x, y};
    if (occupant && canUseUnit) chainTarget.target_unit_id = occupant.id;
    state.stagedPayload = {...state.stagedPayload, chainTarget};
    render();
    return;
  }

  if (!canUseCell && !canUseUnit) {
    if (state.stagedPayload?.targetUnitId && action.preview?.destinations_by_target) return reject("请选择高亮落点");
    if (action.kind === "attack") return reject(attackMissReason(action, x, y, occupant));
    return reject(targetHint);
  }

  if (action.code === "move") {
    performAction({
      type: "move",
      unit_id: state.selectedUnitId,
      x,
      y,
    });
    return;
  }

  if (action.kind === "attack") {
    if (action.preview?.cell_targeted_attack) {
      performAction({
        type: "attack",
        unit_id: state.selectedUnitId,
        x,
        y,
        ...stagedAttackActionPayload(action),
      });
      return;
    }
    const targetUnitId = attackTargetIdAtCell(action, x, y, occupant);
    if (!targetUnitId) return reject(attackMissReason(action, x, y, occupant));
    performAction({
      type: "attack",
      unit_id: state.selectedUnitId,
      target_unit_id: targetUnitId,
      x,
      y,
      ...stagedAttackActionPayload(action),
    });
    return;
  }

  if (action.code === "mana_pull") {
    if (!state.stagedPayload?.targetUnitId) {
      if (!(occupant && canUseUnit)) return reject("请先选择高亮目标");
      state.stagedPayload = { targetUnitId: occupant.id };
      render();
      return;
    }
    if (!canUseCell) return reject("请选择高亮落点");
    performAction({
      type: "skill",
      unit_id: state.selectedUnitId,
      skill_code: action.code,
      target_unit_id: state.stagedPayload.targetUnitId,
      dest_x: x,
      dest_y: y,
    });
    return;
  }

  if (action.code === "descent_moment") {
    if (!state.stagedPayload?.targetUnitId) {
      if (!(occupant && canUseUnit)) return reject("请先选择高亮目标");
      state.stagedPayload = { targetUnitId: occupant.id };
      render();
      return;
    }
    if (!canUseCell) return reject("请选择高亮落点");
    performAction({
      type: "skill",
      unit_id: state.selectedUnitId,
      skill_code: action.code,
      target_unit_id: state.stagedPayload.targetUnitId,
      dest_x: x,
      dest_y: y,
    });
    return;
  }

  if (action.preview?.destinations_by_target) {
    if (!state.stagedPayload?.targetUnitId) {
      if (!(occupant && canUseUnit)) return reject("请先选择高亮目标");
      state.stagedPayload = { targetUnitId: occupant.id };
      render();
      return;
    }
    if (!canUseCell) return reject("请选择高亮落点");
    performAction({
      type: "skill", unit_id: state.selectedUnitId, skill_code: action.code,
      target_unit_id: state.stagedPayload.targetUnitId,
      ...(action.code === "gentleman_duel" ? { dest_x: x, dest_y: y } : { x, y }),
    });
    return;
  }

  if (action.preview?.requires_target) {
    if (action.target_mode === "cell" || action.kind === "move") {
      performAction({
        type: "skill",
        unit_id: state.selectedUnitId,
        skill_code: action.code,
        x,
        y,
      });
      return;
    }
    if (!occupant || (action.preview.target_unit_ids?.length && !canUseUnit)) return reject("请选择高亮目标");
    performAction({
      type: "skill",
      unit_id: state.selectedUnitId,
      skill_code: action.code,
      target_unit_id: occupant.id,
      x,
      y,
    });
  }
}

export function openKeyboardHelp() {
  const panel = $("keyboard-help");
  if (!panel) return;
  ui.keyboardHelpReturnFocus = document.activeElement;
  panel.classList.remove("hidden");
  panel.setAttribute("aria-hidden", "false");
  syncModalIsolation();
  $("close-keyboard-help")?.focus();
}

export function closeKeyboardHelp() {
  const panel = $("keyboard-help");
  if (!panel) return;
  panel.classList.add("hidden");
  panel.setAttribute("aria-hidden", "true");
  syncModalIsolation();
  ui.keyboardHelpReturnFocus?.focus?.();
  ui.keyboardHelpReturnFocus = null;
}

function eventComesFromTextControl(event) {
  const target = event.target;
  if (!target || typeof target.closest !== "function") return false;
  return Boolean(target.closest("input, select, textarea, [contenteditable='true']"));
}

function clickEnabledControl(id) {
  const control = $(id);
  if (!control || control.disabled || control.classList.contains("hidden")) return false;
  control.click();
  return true;
}

export function focusMainContent(event) {
  event?.preventDefault?.();
  const main = $("main-content");
  if (!main) return;
  main.scrollIntoView({ block: "start" });
  main.focus({ preventScroll: true });
}

function activeModalDialog() {
  for (const id of ["keyboard-help", "profile-modal"]) {
    const dialog = $(id);
    if (dialog && !dialog.classList.contains("hidden")) return dialog;
  }
  return null;
}

function trapDialogFocus(event, dialog) {
  if (event.key !== "Tab") return false;
  const controls = [...dialog.querySelectorAll(
    "button:not([disabled]):not(.hidden), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [href], [tabindex]:not([tabindex='-1'])",
  )].filter((control) => control.getClientRects().length > 0);
  if (!controls.length) return false;
  const first = controls[0];
  const last = controls[controls.length - 1];
  if (event.shiftKey && document.activeElement === first) last.focus();
  else if (!event.shiftKey && document.activeElement === last) first.focus();
  else return false;
  event.preventDefault();
  return true;
}

export function handleBattleKeyboard(event) {
  const activeDialog = activeModalDialog();
  if (activeDialog) {
    if (trapDialogFocus(event, activeDialog)) return;
    if (event.key === "Escape") {
      event.preventDefault();
      if (activeDialog.id === "keyboard-help") closeKeyboardHelp();
      else closeProfileModal();
    }
    return;
  }
  if (eventComesFromTextControl(event)) return;
  if (event.key === "?" || (event.key === "/" && event.shiftKey)) {
    event.preventDefault();
    if (keyboardHelpIsOpen()) closeKeyboardHelp();
    else openKeyboardHelp();
    return;
  }
  if (state.screen !== "battle") return;
  if (event.defaultPrevented) return;
  const readingTarget = document.querySelector("#chain-response:not([hidden]) .cr-reader:not([hidden])");
  if (readingTarget) {
    if (event.key === "Escape") {
      event.preventDefault();
      readingTarget.querySelector(".cr-back").click();
    }
    return;
  }
  if ((event.key === "Enter" || event.key === " ") && event.target?.closest?.("#turn-bar, #turn-advice, #battle-right-rail, #selection-tools, #action-wheel, #board-alert button, #lesson-spotlight button")) return;
  // Let Enter activate the focused choice, even if a previous choice is ready.
  if (event.key === "Enter" && isChainMode() && event.target?.closest?.("button,summary")) return;
  const key = String(event.key || "").toLowerCase();
  let handled = false;
  if (event.key === "Escape") handled = clickEnabledControl("cancel-targeting");
  else if (event.key === "Enter") handled = clickEnabledControl("complete-targeting");
  else if (key === "e") handled = clickEnabledControl("end-turn");
  else if (event.key === "[") handled = clickEnabledControl("replay-step-back");
  else if (event.key === "]") handled = clickEnabledControl("replay-step-forward");
  else if (event.code === "Space" || event.key === " ") handled = clickEnabledControl("replay-pause");
  if (handled) event.preventDefault();
}
