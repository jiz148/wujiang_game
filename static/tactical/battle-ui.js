import { actionTip, placeTrainingTip } from './training-hints.js';
// Battle screen rendering: board, units, action panel and log.
import { $ } from '../core/dom.js';
import { attachmentHost } from '../core/net.js';
import { battleSeatLabel, battleTeamLabel, roomTeamIds } from './teams.js';
import { boardChoice, boardChoiceHint, isBoardChoice } from './board-choices.js';
import { allocationHint, promptAllocation, showAllocation } from './stat-allocation.js';
import { optionEntries, setStagedMovePath, setStagedOptionCode, setStagedPatternChoice, skillTargetAtCell, usesTargetOptions } from './targeting.js';
import { showLargeMove } from './large-move.js';
import { renderSelectionTools, repositionSelectionTools } from './selection-tools.js';
import { placeBoardPanel } from './board-panel.js';
import { nextPatternSelectionCells } from './targeting.js';
import { renderActionRecap } from './action-recap.js';
import { closeActionSwitch, holdingBoardChoice, updateActionSwitch } from './battle-controls.js';
import { paintAim, paintEnemyRange, wheelAvoidCells } from './action-aim.js';
import { selectionOutcome } from './outcome-preview.js';
import { rectangleOptions } from './range-shapes.js';
import { aimedAttackTarget, attackCostText, describeAttack, paintAttackPreview, placeAttackPreview, setBoardHover } from './attack-preview.js';
import { actionHintPosition, actionSkillText, actionWheelPosition, actionWithSkillDetails, wheelViewport } from './action-readability.js';
import { actionAllowance } from './action-resources.js';
import { activeReader, bindReader, bindSkillSelect, percentageControls, updatePercentage } from './choice-reader.js';
import { choiceMarkup, effectChoice, optionDetail, percentageChoices, skillChoice, skillRemaining, unitChoice } from './choice-info.js';
import { attackGuide, withinAttackGuide } from './attack-guide.js';
import { scheduleLessonCoach } from './lesson-coach.js';
import { positionCombatCues } from './combat-cues.js';
import { renderDirectionPicker } from './direction-picker.js';
import { renderChainBoard } from './chain-board.js';
import { renderChainResponse, visibleChain } from './chain-response.js';
import { shieldChoice } from './chain-targets.js';
import { battleRoundProgress, markTurnUnit, renderTurnBar, turnHoverId, visibleTurns } from './turn-bar.js';
import { clearTacticalPeek, renderTacticalPeek, retainTacticalPeek } from './tactical-peek.js';
import { renderUnitDetails } from './unit-details.js';
import { skillPaymentOnly, skillPaymentOptions, skillPaymentPending, stagedSkillPaymentCode } from '../tactical/targeting.js';
import { applyBoardCamera, boardBasePixels, clampBoardZoom } from '../core/events.js';
import { renderHeroAdvice, syncAdviceHover } from './hero-advice.js';
import { activeBundles, activeOccupantAt, allUnits, boardPieceZIndex, boardUnits, bundleFor, canInteract, currentRespawnPrompt, hasBattle, hasRoom, hoveredUnit, inspectBoardUnit, inspectedUnit, isAiTakeover, isChainMode, isDamageChoiceMode, isGameOver, isReplayMode, isRespawnMode, selectedUnit, sharedBodyCell, stagedTarget, unitById, unitFootprintBounds, unitHasLargeFootprint, unitOccupiedCells, viewerPlayerId, viewerTeamId } from '../core/net.js';
import { render } from '../core/render.js';
import { applyScreen } from '../core/router.js';
import { state, ui } from '../core/state.js';
import { effectiveProfileName } from '../platform/auth.js';
import { currentBattleLaunch, isCampaignBattleLaunch } from '../bridge/battle-launch.js';
import { isRandomRoomMode, loadReplayStep, onActionClick, performAction, roomModeMeta, setArmyOrder, shouldShowLobbyPanel } from '../tactical/room-api.js';
import { clearActionSelection } from '../tactical/session.js';
import { actionLabel, actionLimitLabel, actionManaLabel, actionNeedsTarget, actionTierLabel, actionTimingLabel, actionTitle, bodyDirectionSelection, canCompleteTargetSelection, choicePatternSelection, crowFormationSelection, currentPreview, fieldEffectMarker, fieldEffectsByCell, hasCancelableTargetSelection, movePathSelection, multiUnitSelection, unitPathSelection, normalizedPatternCells, optionSelection, patternSelection, patternSelectionCanComplete, randomRoomFallbackSummary, randomRoomRosterSize, reviveUnitCellSelection, stagedAttackVariantCode, stagedCrowFormationRavenIds, stagedCrowFormationTargetId, stagedMovePath, stagedMultiTargetIds, stagedOptionCode, stagedOptionTargetId, stagedPatternCells, stagedPatternChoiceCode, stagedReviveCell, stagedReviveUnitId, stagedStatCells, stagedStatName, stagedUnitCellsPlacements, stagedUnitCellsTargetId, stagedUnitDirectionTargetId, stagedUnitPath, stagedUnitPathTargetId, statCellRequired, statCellSelection, unitCellsSelection, unitIsSelectableTarget } from '../tactical/targeting.js';
import { skillPathSelection, stagedSkillPath } from '../tactical/targeting.js';
import { actionByCode, actionWheelLayer, displayActions, fieldEffectDuration, fieldEffects, flushPendingArmyVfx, hpRatio, manaDisplayClass, manaPipsMarkup, positionKey, positionsToSet, renderBattleVfx, selectedAction, trimNumber, tutorialState, unitBoundsRelativeToStage } from '../tactical/vfx.js';

export function renderScreens() {
  applyScreen();
}

function hideBoardHint() {
  const node = $("board-alert");
  if (!node) return;
  node.className = "board-alert board-hint hidden";
  node.innerHTML = "";
}

let lastHint = null;
function showBoardHint(title, body, actionsHtml = "") {
  const node = $("board-alert");
  if (!node) return;
  // A refresh with the same prompt must preserve presses, scroll, native
  // select values and checkbox selections. Never reuse a new turn's choices.
  const menu = JSON.stringify([state.room?.room_id, state.room?.input_version, state.selectedUnitId,
    state.selectedActionCode, state.battle?.pending_damage_choice?.prompt_id,
    state.stagedPayload?.targetUnitId, title]);
  const key = JSON.stringify([menu, body, actionsHtml]);
  if (lastHint?.key === key && lastHint.anchor === node.firstElementChild) return;
  // A selection changes the highlighted entry and the instructions, but
  // the player is still reading the same list. Keep both scroll positions.
  const retain = actionsHtml && lastHint?.menu === menu && lastHint.anchor === node.firstElementChild;
  const offsets = retain && Array.from(node.querySelectorAll(".board-hint__actions, .board-target-options__list"), el => el.scrollTop);
  node.className = "board-alert board-hint is-active" + (actionsHtml ? " is-choice-panel" : "");
  const name = escapeStatusMarkup(String(title || "选择"));
  node.innerHTML = `
    ${actionsHtml ? `<strong class="board-hint__title">${name}</strong>` : ""}
    <button type="button" class="board-hint__icon" aria-label="${name}说明">${actionsHtml ? "?" : "!"}</button>
    <div class="board-hint__pop" role="tooltip">
      <strong>${name}</strong>
      <span>${body}</span>
    </div>
    ${actionsHtml ? `<div class="board-hint__actions board-alert-actions">${actionsHtml}</div>` : ""}
  `;
  lastHint = {key, menu, anchor:node.firstElementChild};
  if (!actionsHtml) return;
  for (const select of node.querySelectorAll("[data-unit-skill-code], [data-agency-skill], [data-heaven-skill]")) {
    bindSkillSelect(select, (button, code) => bindChoiceButton(button, () => boardOptionDetail(select, code)));
  }
  for (const button of node.querySelectorAll("[data-mimic-code], [data-unit-skill-declare-code], [data-ancient-fusion-skill], [data-option-code], [data-pattern-choice], [data-revive-unit-id], [data-skill-payment], [data-stat-choice], [data-attack-variant]")) {
    bindChoiceButton(button, () => boardOptionDetail(button));
  }
  if (offsets) node.querySelectorAll(".board-hint__actions, .board-target-options__list").forEach((el,i) => {
    el.scrollTop = offsets[i] || 0;
  });
}

function boardOptionDetail(button, selectedCode) {
  const action = selectedAction();
  const selection = action?.preview?.selection;
  if (!action) return null;
  const data = button.dataset;
  if (data.attackVariant != null) {
    const variant = data.attackVariant
      ? action.attackVariants?.find(item => String(item.code) === data.attackVariant) : action;
    if (!variant) return null;
    const entry = actionPresentation(variant, selectedUnit());
    return {kind:"effect", name:entry.name, cost:entry.cost, remaining:entry.remaining,
      description:entry.original || entry.supplement};
  }
  const sourceId = data.mimicSource ?? data.unitSkillDeclareTarget ?? data.unitSkillCode
    ?? (data.agencySkill != null ? $("board-alert").querySelector("[data-agency-target]")?.value
      : data.heavenSkill != null ? $("board-alert").querySelector("[data-heaven-target]")?.value : null);
  if (sourceId != null || data.ancientFusionSkill != null) {
    const targets = data.heavenSkill != null ? action.preview.heaven_punishment_targets : selection?.targets;
    const source = targets?.find(item => String(item.unit_id) === sourceId);
    const skills = data.ancientFusionSkill != null ? selection?.skills : source?.skills;
    const code = data.mimicCode ?? data.unitSkillDeclareCode ?? data.ancientFusionSkill ?? selectedCode ?? button.value;
    const skill = skills?.find(item => String(item.code) === code);
    return skillChoice(skill, sourceId == null ? selectedUnit() : unitById(sourceId) || source, action.code);
  }
  if (data.reviveUnitId != null) {
    return selection?.candidates?.find(u => u.id === data.reviveUnitId)?.choice_detail ||
      unitChoice(state.battle?.destroyed_units?.find(u => u.id === data.reviveUnitId));
  }
  const entries = data.optionCode != null ? optionEntries(action) : data.patternChoice != null ? selection?.choices
    : data.statChoice != null ? selection?.stats : skillPaymentOptions(action);
  const code = data.optionCode ?? data.patternChoice ?? data.statChoice ?? data.skillPayment;
  const entry = entries?.find(item => String(item.code) === code);
  return effectChoice(entry, action, selectedUnit());
}

function attackVariantButtons(action) {
  const variants = action?.attackVariants || [];
  if (!variants.length) return "";
  const selected = stagedAttackVariantCode(action);
  return [
    `<button type="button" class="board-alert-choice ${selected ? "" : "is-selected"}" data-attack-variant="">普攻</button>`,
    ...variants.map((entry) => `
      <button type="button" class="board-alert-choice ${selected === String(entry.code) ? "is-selected" : ""}" data-attack-variant="${entry.code}">${entry.name}</button>
    `),
  ].join("");
}

function showPlacementHint(prompt, placement) {
  const node = $("board-alert");
  if (!node) return;
  const tied = placement.cells.get(state.stagedPayload?.choiceCell) || [];
  const key = JSON.stringify(["placement", state.room?.room_id, state.room?.input_version, prompt.unit_id,
    prompt.prompt_id, placement.title, state.battleSubmitting, tied, placement.buttons, placement.path,
    [...placement.cells.keys()]]);
  if (lastHint?.key === key && lastHint.anchor === node.firstElementChild) return;
  node.className = "board-alert board-placement";
  // Keep the prompt away from the part of the board where choices are clustered.
  const middle = state.battle.board.height / 2;
  let balance = 0;
  for (const key of placement.cells.keys()) balance += Number(key.split(",")[1]) < middle ? 1 : -1;
  if (balance > 0) node.classList.add("is-bottom");
  node.innerHTML = "";
  const heading = document.createElement("strong");
  heading.textContent = placement.title;
  const help = document.createElement("span");
  help.textContent = state.battleSubmitting ? "正在提交选择…"
    : tied.length ? "该格可供多个单位使用，请选择单位。" : boardChoiceHint(prompt);
  node.append(heading, help);
  lastHint = {key, anchor:heading};
  const addChoice = (name, value) => {
    const button = document.createElement("button");
    button.className = "board-alert-choice";
    button.type = "button";
    button.textContent = name;
    button.disabled = state.battleSubmitting;
    if (prompt.option_details?.[value]) {
      bindChoiceButton(button, () => state.battle?.pending_damage_choice?.option_details?.[value]);
    }
    button.addEventListener("click", () => {
      const current = state.battle?.pending_damage_choice;
      if (!canInteract() || !current || current.unit_id !== prompt.unit_id ||
          current.prompt_id !== prompt.prompt_id || lastHint?.key !== key ||
          (value !== "decline" && !current.options?.includes(value))) return;
      onActionClick({ kind: "damage_choice", target_unit_id: value });
    });
    node.append(button);
  };
  for (const entry of tied) {
    const unit = unitById(entry.unitId);
    const at = unit?.position;
    const suffix = at ? `（${at.x + 1},${at.y + 1}）` : "";
    addChoice(entry.label || `${unit?.name || entry.unitId}${suffix}`, entry.value);
  }
  for (const entry of placement.buttons) addChoice(entry.name, entry.value);
}

let placeMovePanel = null;

// Place after rendering, including when the same prompt was reused. The
// camera, side drawer or viewport can move without changing the action.
function placeChoicePanel(panel) {
  const board = $("board");
  const prompt = state.battle?.pending_damage_choice;
  const action = selectedAction();
  const payload = state.stagedPayload;
  const target = prompt ? unitById(prompt.unit_id) : unitById(stagedOptionTargetId(action)
    || stagedUnitPathTargetId(action) || stagedUnitCellsTargetId(action));
  const cell = unitOccupiedCells(target)[0] || unitOccupiedCells(selectedUnit())[0];
  const [x,y] = prompt && payload?.choiceCell ? payload.choiceCell.split(",").map(Number) : [cell?.x,cell?.y];
  const origin = board.children[y * state.battle.board.width + x];
  // The board stops marking alternative cells after a complete pattern.
  // Keep them clear so a second drag, or a change of mode, is still possible.
  const reserved = action && stagedPatternCells(action).length ? nextPatternSelectionCells(action, []) : [];
  placeBoardPanel(panel, board, origin, reserved);
}

let choiceResize;
function layoutBoardChoices(panel) {
  if (!panel || panel.classList.contains("large-move-panel")) return;
  if (panel.classList.contains("stat-allocation") ||
      panel.classList.contains("board-placement") && panel.querySelector("button")) panel.classList.add("is-choice-panel");
  if (!panel.classList.contains("is-choice-panel")) {
    panel.style.left = "";
    panel.style.top = "";
    return;
  }
  placeChoicePanel(panel);
  // Opening a skill list or collapsing an allocation changes only the DOM.
  // Measure again without rebuilding controls or clearing an in-progress drag.
  if (!choiceResize && typeof ResizeObserver !== "undefined") {
    choiceResize = new ResizeObserver(() => {
      if (state.screen !== "battle" || !panel.classList.contains("is-choice-panel")) return;
      placeChoicePanel(panel);
      repositionSelectionTools();
    });
    choiceResize.observe(panel);
  }
}

function paymentChoices(action) {
  const paymentOptions = skillPaymentOptions(action);
  const paymentCode = stagedSkillPaymentCode(action);
  return paymentOptions?.length > 1 ? paymentOptions.map((entry) => {
    const selected = entry.code === paymentCode;
    return `<button type="button" class="board-alert-choice ${selected ? "is-selected" : ""}"
      data-skill-payment="${escapeStatusMarkup(entry.code)}" aria-pressed="${selected}">${escapeStatusMarkup(entry.label || entry.code)}</button>`;
  }).join("") : "";
}

function renderBoardAlert() {
  if (!state.battle || isGameOver() || state.screen !== "battle") {
    hideBoardHint();
    return;
  }

  const prompt = state.battle.pending_damage_choice;
  const allocation = promptAllocation(prompt);
  if (allocation) {
    if (!canInteract() && !state.battleSubmitting) {
      hideBoardHint();
      return;
    }
    showAllocation($("board-alert"), allocation, {
      key: JSON.stringify([state.room?.room_id, prompt.unit_id, prompt.prompt_id]),
      title: unitById(prompt.unit_id)?.name || "当前单位",
      codes: prompt.options,
      busy: state.battleSubmitting,
      confirm(values) {
        if (!canInteract() || state.battle?.pending_damage_choice?.prompt_id !== prompt.prompt_id) return;
        performAction({ type: "damage_choice", unit_id: prompt.unit_id,
          prompt_id: prompt.prompt_id, allocation: values });
      },
    });
    return;
  }
  const placement = boardChoice(prompt);
  if (placement) {
    if (canInteract() || state.battleSubmitting) showPlacementHint(prompt, placement);
    else hideBoardHint();
    return;
  }
  const action = selectedAction();
  const paymentOptions = skillPaymentOptions(action);
  const paymentButtons = paymentChoices(action);
  if (action && skillPaymentPending(action)) {
    showBoardHint(actionTitle(action), paymentOptions.length ? "请选择免费或付费。" : "当前没有可用的施放方式。", paymentButtons);
    return;
  }
  if (action && skillPaymentOnly(action)) {
    showBoardHint(actionTitle(action), "点击“完成选择”施放。", paymentButtons);
    return;
  }

  if (action?.preview?.selection?.mode === "unit_skill_multi") {
    const escape = (value) => String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
    const selection = action.preview.selection;
    const rows = (selection.targets || []).map((target) => `
      <div class="skill-choice-row"><label><input type="checkbox" data-unit-skill-unit="${escape(target.unit_id)}">
      ${escape(target.name)}</label><select data-unit-skill-code="${escape(target.unit_id)}">${(target.skills || []).map((skill) =>
        `<option value="${escape(skill.code)}">${escape(skill.name)}</option>`).join("")}</select></div>
    `).join("");
    showBoardHint(action.name, selection.prompt || "选择单位和各一项技能。",
      `${rows}<button type="button" class="board-alert-choice" data-unit-skill-confirm>确认选择</button>`);
    return;
  }

  if (action?.preview?.selection?.mode === "ancient_fusion") {
    const escape = (value) => String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
    const selection = action.preview.selection;
    const buttons = (selection.targets || []).flatMap((target) => (selection.skills || []).map((skill) =>
      `<button type="button" class="board-alert-choice" data-ancient-fusion-target="${escape(target.unit_id)}" data-ancient-fusion-skill="${escape(skill.code)}">${escape(target.name)}${target.recipient_name && target.recipient_name !== target.name ? ` → ${escape(target.recipient_name)}` : ""} · 继承${escape(skill.name)}</button>`
    )).join("");
    showBoardHint("古代融合", "选择受体和传承技能后，施放者会被破坏；受体永久攻守速+1，并获得施放者的特性。", buttons);
    return;
  }

  if (action?.preview?.selection?.mode === "unit_skill_declare") {
    const escape = (value) => String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
    const selection = action.preview.selection;
    const buttons = (selection.targets || []).flatMap((target) => (target.skills || []).map((skill) =>
      `<button type="button" class="board-alert-choice" data-unit-skill-declare-target="${escape(target.unit_id)}" data-unit-skill-declare-code="${escape(skill.code)}">${escape(target.name)} · ${escape(selection.verb || "选择")}${escape(skill.name)}</button>`
    )).join("");
    showBoardHint(action.name, selection.prompt || "选择场上单位的一项技能。", buttons);
    return;
  }

  if (action?.preview?.selection?.mode === "mimic_skill") {
    const escape = (value) => String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
    const buttons = (action.preview.selection.targets || []).flatMap((source) => source.skills.map((skill) =>
      `<button type="button" class="board-alert-choice" data-mimic-source="${escape(source.unit_id)}" data-mimic-code="${escape(skill.code)}" aria-disabled="${!skill.action.available}">
        <b>${escape(skill.name)}</b><span>${escape(source.name)}</span>
        <small>${escape(skillChoice(skill,source,action.code).cost || "按选择计费")}</small>
      </button>`
    )).join("");
    showBoardHint(action.name, "选择技能后，按高亮范围选择目标或落点。费用与使用限制按自身计算，其他特殊代价仍需支付。", buttons);
    return;
  }

  if (action?.preview?.selection?.mode === "agency_contract" && !action.preview.selection.attached) {
    const escape = (value) => String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
    const targets = action.preview.selection.targets || [];
    const source = targets.find((entry) => entry.unit_id === state.stagedPayload?.agencyTarget) || targets[0];
    const labels = { attack: "攻", defense: "守", speed: "速", attack_range: "范", mana: "魔" };
    const options = (entries, selected) => entries.map(([value, label]) => `<option value="${escape(value)}" ${value === selected ? "selected" : ""}>${escape(label)}</option>`).join("");
    const controls = source ? `
      <label>载体 <select data-agency-target>${options(targets.map((entry) => [entry.unit_id, entry.name]), source.unit_id)}</select></label>
      <label>属性 <select data-agency-stat>${options(action.preview.selection.stats.map((name) => [name, labels[name]]), state.stagedPayload?.agencyStat || "attack")}</select></label>
      <div class="skill-choice-row">技能 <select data-agency-skill>${options(source.skills.map((skill) => [skill.code, skill.name]), state.stagedPayload?.agencySkill || source.skills[0]?.code)}</select></div>
      <button type="button" class="board-alert-choice" data-agency-bind>确认附着</button>` : "";
    showBoardHint("代行契约", source ? "选择载体、要借用的属性和技能，再确认附着。附着期间随载体移动。" : "当前没有可用载体。", controls);
    return;
  }

  if (action?.code === "heaven_punishment") {
    const escape = (value) => String(value).replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[char]));
    const targets = action.preview?.heaven_punishment_targets || [];
    const target = targets.find((entry) => entry.unit_id === state.stagedPayload?.heavenTarget) || targets[0];
    const selectedSkill = target?.skills?.find((entry) => entry.code === state.stagedPayload?.heavenSkill) || target?.skills?.[0];
    const option = (value, label, selected) => `<option value="${escape(value)}" ${value === selected ? "selected" : ""}>${escape(label)}</option>`;
    const controls = target ? `
      <label>敌方单位 <select data-heaven-target>${targets.map((entry) => option(entry.unit_id, entry.name, target.unit_id)).join("")}</select></label>
      <div class="skill-choice-row">封印技能 <select data-heaven-skill>${target.skills.map((entry) => option(entry.code, entry.name, selectedSkill?.code)).join("")}</select></div>
      <button type="button" class="board-alert-choice" data-heaven-select>确定目标和技能</button>` : "";
    const chosen = stagedPatternCells(action);
    showBoardHint("天罚", target
      ? `${state.stagedPayload?.heavenTarget ? "已确定封印目标；" : "先确定要封印的敌人和技能；"}再在棋盘选覆盖目标的 5×5 区域。当前已选 ${chosen.length} 格。`
      : "当前范围没有公开主动技能可选。", controls);
    return;
  }

  if (isChainMode() && !action) {
    hideBoardHint();
    return;
  }

  if (isRespawnMode()) {
    const prompt = currentRespawnPrompt();
    const unit = unitById(prompt?.unit_id || "");
    showBoardHint(prompt?.kind === "hell_rebirth" ? "特性触发返场" : "重新出现",
      prompt?.kind === "hell_rebirth"
        ? `${unit?.name || "该武将"} 将以0魔回场。请点击蓝色高亮的合法相邻格。`
        : `${unit?.name || "该单位"} 即将重新出现。请点击蓝色高亮的最近可用格子。`);
    return;
  }

  if (action && movePathSelection(action)) {
    if (placeMovePanel) {
      placeMovePanel();
      return;
    }
    const chosenCells = stagedMovePath(action);
    showBoardHint(
      actionTitle(action),
      `${chosenCells.length ? `已选 ${chosenCells.length} 步，可继续选路或撤回。` : "点高亮终点自动寻路，也可逐格点选或拖动。"} 确认后移动。`,
    );
    return;
  }
  if (action && skillPathSelection(action)) {
    const cells = stagedSkillPath(action);
    showBoardHint(actionTitle(action),
      `点选或拖动绘制攻击路径，已选 ${cells.length}/${skillPathSelection(action).max_steps} 格。点击已选格可回退。`);
    return;
  }
  if (action && unitPathSelection(action)) {
    const chosenId = stagedUnitPathTargetId(action);
    const path = stagedUnitPath(action);
    const selection = unitPathSelection(action);
    if (chosenId) {
      // The candidate menu would otherwise cover the first step next to
      // the target. The selection bar can bring it back with 换目标.
      const name = unitById(chosenId)?.name || selection.subject_label || "目标";
      showBoardHint(actionTitle(action),
        `从${escapeStatusMarkup(name)}所在的起点出发，逐格点选或拖动。已选 ${path.length}/${selection.max_steps} 步，点「完成选择」才会提交。`);
      return;
    }
    const buttons = (action.preview.target_unit_ids || []).map(unitById).filter(Boolean).map((target) => `
      <button type="button" class="board-alert-choice" data-unit-path-target="${escapeStatusMarkup(target.id)}">${escapeStatusMarkup(target.name)}</button>
    `).join("");
    showBoardHint(actionTitle(action), selection.instruction || "先选择目标单位，再逐格指定路径。", buttons);
    return;
  }

  if (action?.code === "mana_pull" && !state.stagedPayload?.targetUnitId) {
    showBoardHint("魔力牵引", "先点击被牵引的单位,再点击 1 到 3 格直线落点。");
    return;
  }

  if (action?.code === "mana_pull" && state.stagedPayload?.targetUnitId) {
    const target = stagedTarget();
    showBoardHint("魔力牵引", `已选中 ${target?.name || "目标"},请点击其 1 到 3 格的直线落点。`);
    return;
  }

  if (action?.code === "descent_moment" && !state.stagedPayload?.targetUnitId) {
    showBoardHint("降临时刻", "先点击带有抹杀计数点的对方单位，再点击其周围合法落点。");
    return;
  }

  if (action?.code === "descent_moment" && state.stagedPayload?.targetUnitId) {
    const target = stagedTarget();
    showBoardHint("降临时刻", `已选中 ${target?.name || "目标"}，请点击其周围蓝色高亮落点。`);
    return;
  }

  if (action?.preview?.destinations_by_target) {
    const target = stagedTarget();
    showBoardHint(actionTitle(action), state.stagedPayload?.targetUnitId
      ? `已选中 ${target?.name || "目标"}，请点击蓝色高亮的合法落点。`
      : "先点击高亮目标，再选择与它对应的合法落点。");
    return;
  }

  if (action && isChainMode() && (action.code === "backstep_shot" || multiUnitSelection(action))) {
    hideBoardHint();
    return;
  }

  if (action && multiUnitSelection(action)) {
    const chosenIds = stagedMultiTargetIds(action);
    showBoardHint(
      actionTitle(action),
      multiUnitSelection(action).prompt
        || `${chosenIds.length ? `已选择 ${chosenIds.length} 个目标。` : "请点击高亮单位来选择目标。"} 选好后可以点击“完成选择”，再次点击同一目标可取消。`,
    );
    return;
  }
  if (action && unitCellsSelection(action)) {
    const placements = stagedUnitCellsPlacements(action);
    const selectedId = stagedUnitCellsTargetId(action);
    const buttons = (unitCellsSelection(action).candidates || []).map((entry) => {
      const selected = placements.some((placed) => String(placed.id) === String(entry.id));
      const name = unitById(String(entry.id))?.name || String(entry.id);
      return `<button type="button" class="board-alert-choice ${selected || selectedId === String(entry.id) ? "is-selected" : ""}" data-unit-cells-target="${entry.id}">${name}${selected ? " ✓" : ""}</button>`;
    }).join("");
    showBoardHint(actionTitle(action), `已选 ${placements.length} 名。点击单位，再点击高亮落格；再次点击已选单位可取消。选择好后点“完成选择”。`, buttons);
    return;
  }
  if (action && crowFormationSelection(action)) {
    const target = stagedCrowFormationTargetId(action);
    const chosen = stagedCrowFormationRavenIds(action);
    const need = Number(crowFormationSelection(action).count);
    showBoardHint(actionTitle(action), target
      ? `已选阵法目标；选择其周围 ${need} 只要牺牲的报信乌鸦（已选 ${chosen.length} 只），然后点击“完成选择”。再次点击目标可重选。`
      : `先点击高亮的阵法目标，再选择其周围 ${need} 只报信乌鸦。`);
    return;
  }

  if (action && optionSelection(action)) {
    const selection = optionSelection(action);
    if (rectangleOptions(selection)) {
      hideBoardHint();
      return;
    }
    const chosen = stagedOptionCode(action);
    const entries = optionEntries(action);
    if (percentageChoices(entries)) {
      showBoardHint(actionTitle(action), selection.prompt || "拖动或点击数字选择百分比。", percentageControls);
      updatePercentage($("board-alert").querySelector(".percentage-choice"), chosen, code => {
        if (!canInteract() || selectedAction()?.code !== action.code) return;
        setStagedOptionCode(code);
        render();
      });
      return;
    }
    const buttons = entries.map((entry) => {
      const code = String(entry.code ?? "");
      const original = entry.choice_detail?.kind === "trait" && entry.choice_detail.description;
      return `<button type="button" class="board-alert-choice ${chosen === code ? "is-selected" : ""}"
        data-option-code="${escapeStatusMarkup(code)}" aria-pressed="${chosen === code}"
        aria-disabled="${Boolean(entry.disabled)}">${escapeStatusMarkup(String(entry.label || code))}${
          original ? `<small class="trait-option-text">${escapeStatusMarkup(original)}</small>` : ""}</button>`;
    }).join("");
    let controls = buttons;
    if (usesTargetOptions(action)) {
      const target = unitById(stagedOptionTargetId(action));
      const ready = entries.some(entry => !entry.disabled && String(entry.code) === chosen);
      const hint = !target ? "点击高亮单位" : !entries.length ? "请更换目标"
        : ready ? "点击「完成选择」确认" : "请选择一项";
      const title = target ? target.name : actionTitle(action);
      controls = `<div class="board-target-options">
        <div role="status"><strong>${escapeStatusMarkup(title)}</strong> · ${hint}</div>
        ${buttons ? `<div class="board-target-options__list">${buttons}</div>` : ""}
      </div>`;
    }
    showBoardHint(actionTitle(action), selection.prompt || "选择效果后点击完成选择。", controls);
    return;
  }

  if (action && statCellSelection(action)) {
    const chosenCells = stagedStatCells(action);
    const required = statCellRequired(action);
    const statName = stagedStatName(action);
    const statButtons = (statCellSelection(action).stats || []).map((entry) => `
      <button type="button" class="board-alert-choice ${statName === entry.code ? "is-selected" : ""}" data-stat-choice="${entry.code}">${entry.label}</button>
    `).join("");
    const hint = statCellSelection(action).prompt
      || `先选择要吸取的能力值，再选择 ${required} 个新增占格。当前已选 ${chosenCells.length} 个新增格。`;
    showBoardHint(actionTitle(action), hint, statButtons);
    return;
  }

  if (action && reviveUnitCellSelection(action)) {
    const selectedId = stagedReviveUnitId(action);
    const selectedCell = stagedReviveCell(action);
    const candidates = reviveUnitCellSelection(action).candidates || [];
    const buttons = candidates.map((entry) => `
      <button type="button" class="board-alert-choice ${selectedId === String(entry.id) ? "is-selected" : ""}" data-revive-unit-id="${entry.id}">${entry.name}</button>
    `).join("");
    const selection = reviveUnitCellSelection(action);
    const subject = selection?.subject_label || "复活单位";
    const instruction = selection?.instruction || "先选择一个已被破坏的单位，再点击周围高亮格作为落点。";
    showBoardHint(
      actionTitle(action),
      selectedId ? `已选择${subject}${selectedCell ? "和落点" : "，现在点击高亮格作为落点"}。` : instruction,
      buttons,
    );
    return;
  }

  if (action && choicePatternSelection(action)) {
    const chosenCells = stagedPatternCells(action);
    const canComplete = patternSelectionCanComplete(action, chosenCells);
    const choiceCode = stagedPatternChoiceCode(action);
    const choiceLabel = (choicePatternSelection(action).choices || []).find(
      (entry) => String(entry.code) === choiceCode,
    )?.label || choiceCode;
    const selection = choicePatternSelection(action);
    if (selection.allocation) {
      if (!canInteract()) {
        hideBoardHint();
        return;
      }
      if (choiceCode) {
        showBoardHint(actionTitle(action), canComplete ? "点击完成选择，确认落点。" : selection.cell_prompt,
          `<button type="button" class="board-alert-choice" data-edit-allocation>${escapeStatusMarkup(choiceLabel)} · 重分配</button>`);
        const edit = $("board-alert")?.querySelector("[data-edit-allocation]");
        if (edit) edit.onclick = () => {
          setStagedPatternChoice("");
          state.stagedPayload = { ...state.stagedPayload, allocationDraft: choiceCode.split(",").map(Number) };
          render();
        };
        return;
      }
      showAllocation($("board-alert"), selection.allocation, {
        key: JSON.stringify([state.room?.room_id, state.battle.turn_number, state.selectedUnitId, action.code]),
        title: action.name, next: true, initial: state.stagedPayload?.allocationDraft,
        codes: selection.choices.map(entry => String(entry.code)),
        confirm(values) {
          if (!canInteract() || selectedAction()?.code !== action.code) return;
          setStagedPatternChoice(values.join(","));
          render();
        },
      });
      return;
    }
    const choiceButtons = (choicePatternSelection(action).choices || []).map((entry) => `
      <button type="button" class="board-alert-choice ${choiceCode === String(entry.code) ? "is-selected" : ""}" data-pattern-choice="${entry.code}">${entry.label}</button>
    `).join("");
    if (action.kind === "attack") {
      const variantName = (action.attackVariants || []).find((entry) => String(entry.code) === stagedAttackVariantCode(action))?.name || "普攻";
      const actionButtons = `${attackVariantButtons(action)}${choiceButtons}`;
      if (!choiceCode) {
        showBoardHint(
          actionTitle(action),
          `${action.attackVariants?.length ? `当前是${variantName}。` : ""}先声明这次普攻的前方方向，再点击该方向外侧高亮出来的可攻击目标。`.trim(),
          actionButtons,
        );
        return;
      }
      showBoardHint(
        actionTitle(action),
        `${action.attackVariants?.length ? `当前是${variantName}。` : ""}已声明方向“${choiceLabel}”。现在点击该方向外侧高亮出来的目标格或目标单位即可普攻；若想换方向，直接重新点方向按钮。`.trim(),
        actionButtons,
      );
      return;
    }
    if (!choiceCode) {
      showBoardHint(actionTitle(action), choicePatternSelection(action).choice_prompt || "先选择施放方式，再在棋盘上选取范围。", choiceButtons);
      return;
    }
    if (!chosenCells.length) {
      showBoardHint(actionTitle(action), `已选择 ${choiceLabel}。${choicePatternSelection(action).cell_prompt || "点选或拖动选择范围，再确认施放。"}`, choiceButtons);
      return;
    }
    showBoardHint(
      actionTitle(action),
      `${choiceLabel} · 已选 ${chosenCells.length} 格。${canComplete ? "检查金色范围后即可确认。" : "继续点选或拖过蓝色格。"}`,
      choiceButtons,
    );
    return;
  }

  if (action && patternSelection(action)) {
    const chosenCells = stagedPatternCells(action);
    const canComplete = patternSelectionCanComplete(action, chosenCells);
    if (!chosenCells.length) {
      showBoardHint(actionTitle(action), "点选或拖过高亮格。出现方向键时，可直接调整覆盖范围。", paymentButtons);
      return;
    }
    showBoardHint(
      actionTitle(action),
      `已选 ${chosenCells.length} 格。${canComplete ? "检查金色范围后即可确认。" : "继续点选或拖过蓝色格。"}`,
      paymentButtons,
    );
    return;
  }

  if (action && actionNeedsTarget(action)) {
    const guide = attackGuide(action);
    showBoardHint(actionTitle(action), guide
      ? "淡色为射程，亮框为可选目标。" + (action.preview.target_unit_ids?.length ? "" : "当前没有可选目标。")
      : "请点击棋盘上蓝色高亮的可选目标或范围。");
    if (action.kind === "attack" && !action.preview?.cell_targeted_attack) {
      $("board-alert")?.classList.add("has-attack-tip");
    }
    return;
  }

  hideBoardHint();
}

export function renderBattleEffects() {
  const overlay = $("battle-effects");
  overlay?.classList.add("hidden");
  const node = $("battle-field-list");
  if (!node) return;
  const effects = state.screen === "battle" ? fieldEffects() : [];
  const signature = effects.map((effect) => `${effect.name}|${fieldEffectDuration(effect)}|${effect.description || ""}`).join("\n");
  if (node.dataset.viewKey === signature) return;
  const open = new Set([...node.querySelectorAll("details[open]")].map((item) => item.dataset.effectKey));
  node.dataset.viewKey = signature;
  node.replaceChildren();
  if (!effects.length) {
    const empty = document.createElement("p");
    empty.className = "meta-note";
    empty.textContent = "当前没有战场效果。";
    node.append(empty);
    return;
  }
  effects.forEach((effect) => {
    const key = effect.name || "";
    const item = document.createElement("details");
    item.className = "battle-field-effect";
    item.dataset.effectKey = key;
    if (open.has(key)) item.open = true;
    item.addEventListener("toggle", () => {
      const next = new Set((node.dataset.openKeys || "").split("\n").filter(Boolean));
      if (item.open) next.add(key);
      else next.delete(key);
      node.dataset.openKeys = [...next].join("\n");
    });
    const summary = document.createElement("summary");
    summary.textContent = `${effect.name} · ${fieldEffectDuration(effect)}`;
    const body = document.createElement("p");
    body.textContent = effect.description || "没有额外说明。";
    item.append(summary, body);
    node.append(item);
  });
}

function soldierKindOf(unit) {
  const code = String(unit?.hero_code || "");
  if (code.startsWith("strategy_")) return code.slice("strategy_".length);
  if (!unit?.is_army_soldier) return "";
  const byName = {
    "普通步兵": "infantry",
    "弓兵": "archer",
    "骑兵": "cavalry",
    "守备兵": "garrison",
    "山地兵": "mountain_soldier",
    "以太侦察兵": "ether_scout",
    "城墙工兵": "wall_engineer",
    "雪鬼": "snow_ghost",
    "箭塔": "arrow_tower",
    "火炮": "cannon",
  };
  return byName[unit.name] || "infantry";
}

function soldierIconSvg(kind) {
  const icons = {
    infantry: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.4 2.8 4v4.3c0 3.3 2.2 5.8 5.2 6.5 3-.7 5.2-3.2 5.2-6.5V4L8 1.4z"/></svg>',
    archer: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.1 1.7c4.1 2.2 6.2 4.8 6.2 6.3s-2.1 4.1-6.2 6.3l.5-3.1c2.1-1.1 3.3-2.2 3.3-3.2S5.7 5.9 3.6 4.8z"/><path d="M3.2 8h10.2"/><path d="M11.1 5.7 14.2 8l-3.1 2.3"/></svg>',
    cavalry: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.8 11.8c.4-2.6 1.6-4.5 3.4-5.3L6 3.2h2.4l.6 2.1c.9-.1 1.8.2 2.5.8 1 .8 1.7 2.1 2 3.7l.7 2H3.8zm-.6.8h10v1.4h-10z"/></svg>',
    garrison: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3 13V6.2h2V4.6h2V6.2h2V4.6h2V6.2h2V13H3zm2.2-2.2h5.6V8.4H5.2z"/></svg>',
    mountain_soldier: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M2.4 12.8 6.2 5l2 4.2 1.6-2.8 3.8 6.4H2.4z"/></svg>',
    ether_scout: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 3.2C4.2 3.2 1.6 8 1.6 8s2.6 4.8 6.4 4.8S14.4 8 14.4 8 11.8 3.2 8 3.2zm0 7.4A2.6 2.6 0 1 1 8 5.4a2.6 2.6 0 0 1 0 5.2z"/><circle cx="8" cy="8" r="1.3"/></svg>',
    wall_engineer: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M9.8 2.4 13.6 6l-1.4 1.4-1.2-1.2-5.2 5.2H3.4V8.8l5.2-5.2-1.2-1.2z"/></svg>',
    snow_ghost: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 1.6v12.8M3.4 4.2 12.6 11.8M12.6 4.2 3.4 11.8M8 4.4 6.2 7.1 8 9.8l1.8-2.7z"/></svg>',
    arrow_tower: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M3.2 14V7.1h1.4V5.4h1.5V3.8h1.4V2.4h.8V3.8h1.4V5.4h1.5V7.1h1.4V14H3.2z"/><path d="M6.6 9.2h2.8v4.2H6.6z"/></svg>',
    cannon: '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M1.8 8.6h7.4l4.4-2.6v3.4L9.2 12H1.8z"/><circle cx="4.2" cy="12.5" r="1.6"/><circle cx="8.4" cy="12.5" r="1.6"/><path d="M3.2 6.4h3.2L7.6 8H3.6z"/></svg>',
  };
  return icons[kind] || icons.infantry;
}

function siegeReloadState(unit) {
  const raw = String(unit?.siege_reload_state || "");
  if (raw === "loading" || raw === "ready" || raw === "empty") return raw;
  return unit?.siege_loaded ? "ready" : "empty";
}

function cannonAmmoName(unit) {
  const army = state.battle?.army;
  const ammoId = army?.orders?.[unit?.player_id]?.cannon?.ammo || unit?.siege_ammo || "shell";
  const options = army?.ammo_options?.[unit?.player_id] || [];
  const match = options.find((item) => item.id === ammoId);
  if (match?.name) return match.name;
  const names = { shell: "炮弹", heavy_shell: "重型炮弹", ultra_shell: "超重型炮弹" };
  return names[ammoId] || "炮弹";
}

function siegeReloadLabel(loadState, unit = null) {
  const ammo = unit ? cannonAmmoName(unit) : "";
  if (loadState === "ready") return ammo ? `已装填${ammo}` : "已装填";
  if (loadState === "loading") return ammo ? `正在装填${ammo}` : "正在装填";
  return ammo ? `未装填${ammo}` : "未装填";
}

function pieceCoreMarkup(unit) {
  const kind = soldierKindOf(unit);
  if (kind === "arrow_tower") {
    return `<div class="keep-body" aria-label="${unit.name}">${soldierIconSvg(kind)}</div>`;
  }
  if (kind === "cannon") {
    const load = siegeReloadState(unit);
    return `
      <div class="cannon-body" aria-label="${unit.name}">
        ${soldierIconSvg(kind)}
        <span class="cannon-load is-${load}" title="${siegeReloadLabel(load, unit)}"></span>
      </div>
    `;
  }
  if (kind) {
    return `<div class="piece-icon" aria-label="${unit.name}">${soldierIconSvg(kind)}</div>`;
  }
  return `<div class="piece-name">${unit.name}</div>`;
}

function boardCellAt(x, y) {
  return document.querySelector(`#board .cell[data-x="${x}"][data-y="${y}"]`);
}

function placeMarchPiece(piece, x, y) {
  if (!piece) return;
  const width = Math.max(1, Number(piece.dataset.footprintWidth || 1));
  const height = Math.max(1, Number(piece.dataset.footprintHeight || 1));
  piece.dataset.x = String(x);
  piece.dataset.y = String(y);
  if (piece.classList.contains("is-footprint")) {
    piece.style.gridColumn = `${x + 1} / span ${width}`;
    piece.style.gridRow = `${y + 1} / span ${height}`;
    return;
  }
  const host = boardCellAt(x, y);
  if (!host) {
    piece.classList.remove("is-in-cell");
    piece.style.gridColumn = `${x + 1} / span ${width}`;
    piece.style.gridRow = `${y + 1} / span ${height}`;
    ($("board-pieces") || $("board"))?.append(piece);
    return;
  }
  host.classList.add("has-unit");
  host.append(piece);
}

function armyMarchTraces() {
  const army = state.battle?.army;
  const traces = Array.isArray(army?.move_traces)
    ? army.move_traces.filter((item) => Array.isArray(item?.path) && item.path.length > 1)
    : [];
  return { marchId: String(army?.march_id || ""), traces };
}

function ensureArmyMarchPlayback() {
  const { marchId, traces } = armyMarchTraces();
  if (!hasBattle() || isReplayMode() || isGameOver()) {
    state.lastArmyMarchId = "";
    state.armyMarch = null;
    if (ui.armyMarchTimer) {
      window.clearTimeout(ui.armyMarchTimer);
      ui.armyMarchTimer = 0;
    }
    return [];
  }
  if (!marchId || !traces.length) return [];
  if (globalThis.WujiangBattleFeedback?.reducedMotion()) {
    state.lastArmyMarchId = marchId;
    state.armyMarch = { id: marchId, tick: traces.reduce((max, item) => Math.max(max, item.path.length), 1) - 1 };
    flushPendingArmyVfx();
    return traces;
  }
  if (state.armyMarch?.id !== marchId) {
    if (ui.armyMarchTimer) {
      window.clearTimeout(ui.armyMarchTimer);
      ui.armyMarchTimer = 0;
    }
    state.lastArmyMarchId = marchId;
    state.armyMarch = { id: marchId, tick: 0 };
  }
  return traces;
}

function armyMarchCellForUnit(unit, traces) {
  if (!state.armyMarch || !traces.length) return null;
  const trace = traces.find((item) => String(item.unit_id) === String(unit.id));
  if (!trace) return null;
  const last = trace.path.length - 1;
  if (Number(state.armyMarch.tick || 0) >= last) return null;
  return trace.path[Math.min(state.armyMarch.tick, last)] || null;
}

function applyArmyMarchFrame(traces, tick) {
  traces.forEach((trace) => {
    const cell = trace.path[Math.min(tick, trace.path.length - 1)];
    if (!cell) return;
    const piece = document.querySelector(`.board-piece[data-unit-id="${trace.unit_id}"]`);
    if (piece) placeMarchPiece(piece, cell.x, cell.y);
  });
}

function playArmyMarchIfNeeded() {
  const traces = ensureArmyMarchPlayback();
  const marchId = state.armyMarch?.id || "";
  if (!marchId || !traces.length || globalThis.WujiangBattleFeedback?.reducedMotion()) {
    if (!traces.length) flushPendingArmyVfx();
    return;
  }
  const maxLen = traces.reduce((max, item) => Math.max(max, item.path.length), 0);
  applyArmyMarchFrame(traces, state.armyMarch.tick);
  if (state.armyMarch.tick >= maxLen - 1 || ui.armyMarchTimer) return;
  const step = () => {
    if (!state.armyMarch || state.armyMarch.id !== marchId) {
      ui.armyMarchTimer = 0;
      flushPendingArmyVfx();
      return;
    }
    state.armyMarch.tick += 1;
    applyArmyMarchFrame(traces, state.armyMarch.tick);
    if (state.armyMarch.tick < maxLen - 1) {
      ui.armyMarchTimer = window.setTimeout(step, globalThis.WujiangBattleFeedback?.duration?.(110) ?? 110);
    } else {
      ui.armyMarchTimer = 0;
      flushPendingArmyVfx();
    }
  };
  ui.armyMarchTimer = window.setTimeout(step, globalThis.WujiangBattleFeedback?.duration?.(110) ?? 110);
}

function sideTone(playerId) {
  const viewer = viewerTeamId();
  if (viewer == null && state.room?.team_ids?.length) return "is-neutral";
  if (viewer == null) return Number(playerId) === 1 ? "is-friendly" : "is-hostile";
  return Number(playerId) === Number(viewer) ? "is-friendly" : "is-hostile";
}

// Keep the actual hit targets between polls, even if the server sent fresh
// objects. Markers, placements and army marches manage their own child nodes.
const paintedBoards = new WeakMap();
const paintedPieces = new WeakMap();
const paintedFields = new WeakMap();

function boardCells(board, width, height, reusable) {
  const key = JSON.stringify([state.room?.room_id, state.room?.match_id,
    state.room?.viewer_player_id, state.replayMode, width, height]);
  const last = paintedBoards.get(board);
  if (reusable && last?.key === key && board.childElementCount === width * height) {
    return last.cells;
  }
  board.innerHTML = "";
  const cells = [];
  if (reusable) paintedBoards.set(board, {key, cells});
  else paintedBoards.delete(board);
  return cells;
}

export function renderBoard() {
  renderChainResponse({canCommand:viewerMustCommand, describe:actionPresentation, pick:onActionClick,
    inspect:bindReactionReader,
    prompt:chainQueuedActionPrompt, detailOptions:unitDetailOptions});
  renderTurnBar();
  if (holdingBoardChoice()) {
    applyBoardCamera();
    return;
  }
  placeMovePanel = null;
  const board = $("board");
  const piecesLayer = $("board-pieces");
  const focused = document.activeElement;
  const restoreCell = focused?.matches?.(".cell:focus-visible") && board.contains(focused)
    && (selectedAction()?.kind === "attack" || board.classList.contains("is-large-move")) ? focused.dataset : null;
  board.classList.remove("is-large-move");
  if (piecesLayer) piecesLayer.innerHTML = "";
  const preview = currentPreview();
  const move = preview.largeMove && viewerMustCommand(preview.largeMove.unit) ? preview.largeMove : null;
  const selected = state.selectedActionCode || isChainMode() ? selectedUnit() : inspectedUnit();

  if (!state.battle) {
    board.innerHTML = "";
    paintedBoards.delete(board);
    board.classList.remove("is-large-board");
    board.style.width = "";
    board.style.minWidth = "";
    board.style.maxWidth = "";
    board.style.gridTemplateRows = "";
    if (piecesLayer) {
      piecesLayer.style.gridTemplateColumns = "";
      piecesLayer.style.gridTemplateRows = "";
    }
    applyBoardCamera();
    return;
  }
  const isLargeBoard = state.battle.board.width > 8 || state.battle.board.height > 8;
  board.classList.toggle("is-large-board", isLargeBoard);
  const columns = `repeat(${state.battle.board.width}, minmax(0, 1fr))`;
  const rows = `repeat(${state.battle.board.height}, minmax(0, 1fr))`;
  board.style.gridTemplateColumns = columns;
  board.style.gridTemplateRows = rows;
  board.style.aspectRatio = `${state.battle.board.width} / ${state.battle.board.height}`;
  if (piecesLayer) {
    piecesLayer.style.gridTemplateColumns = columns;
    piecesLayer.style.gridTemplateRows = rows;
  }
  const boardPixels = boardBasePixels(state.battle.board);
  state.boardZoom = clampBoardZoom(state.boardZoom);
  board.style.width = `${Math.round(boardPixels)}px`;
  board.style.minWidth = `${Math.round(boardPixels)}px`;
  board.style.maxWidth = "none";
  const chain = state.battle.pending_chain;
  const chainSource = unitById(chain?.queued_action?.actor_id || "");
  const chainReactor = unitById(chain?.current_unit_id || "");
  const fieldCellMap = fieldEffectsByCell();
  // Only collapse a single shared effect covering the entire board. Two
  // effects with the same abbreviation need not have the same source.
  const wholeField = fieldCellMap.get("0,0")?.[0];
  board.classList.toggle("has-uniform-field", Boolean(wholeField)
    && fieldCellMap.size === state.battle.board.width * state.battle.board.height
    && Array.from(fieldCellMap.values()).every(items => items.length === 1 && items[0] === wholeField));
  const activeAction = selectedAction();
  const guide = activeAction && attackGuide(activeAction);
  const bodySelectionActive = Boolean(preview.placement || bodyDirectionSelection(activeAction));
  const routeSteps = new Map(preview.placement?.path.map((pos, index) => [positionKey(pos), index + 1]));
  const aiPreviewCells = Array.isArray(state.aiPreview?.cells)
    ? state.aiPreview.cells.slice(0, Math.max(0, Number(state.aiPreview.visibleCount || 0)))
    : [];
  const aiPreviewKeys = positionsToSet(aiPreviewCells);
  const aiCurrentKey = aiPreviewCells.length && state.aiPreview.type === "move"
    ? positionKey(aiPreviewCells[aiPreviewCells.length - 1]) : "";
  const placementSize = Number(activeAction?.preview?.placement_size || 1);
  const shipFootprint = activeAction?.preview?.ship_footprint;
  const placementWidth = Number(shipFootprint?.width || placementSize);
  const placementHeight = Number(shipFootprint?.height || placementSize);
  const boardWidth = state.battle.board.width;
  const cellAt = boardCells(board, boardWidth, state.battle.board.height,
    piecesLayer && placementWidth <= 1 && placementHeight <= 1 && !preview.placement && !preview.growth && !move
      && !state.battle.army?.move_traces?.length);
  const stalePieces = new Set();
  const units = boardUnits();
  // Index the displayed footprint (including the origin of step prompts)
  // once per frame. The full occupant resolver is still used for overlaps.
  const occupants = new Map();
  const selectedCells = positionsToSet(unitOccupiedCells(selected));
  const sourceCells = positionsToSet(unitOccupiedCells(chainSource));
  const reactorCells = positionsToSet(unitOccupiedCells(chainReactor));
  const walls = new Set();
  const rocks = new Set();
  const terrain = state.battle.board.terrain;
  for (const item of Array.isArray(terrain) ? terrain : []) {
    const key = `${Number(item.x)},${Number(item.y)}`;
    if (item.kind === "wall") walls.add(key);
    if (item.kind === "big_rock") rocks.add(key);
  }
  const carriers = new Map();
  const attachments = new Map();
  for (const unit of units) {
    for (const cell of unitOccupiedCells(unit)) {
      const key = positionKey(cell);
      if (!occupants.has(key)) occupants.set(key, []);
      const group = occupants.get(key);
      if (group[group.length - 1] !== unit) group.push(unit);
    }
    const host = attachmentHost(unit, units);
    if (!host) continue;
    carriers.set(unit.id, host);
    if (!attachments.has(host.id)) attachments.set(host.id, []);
    attachments.get(host.id).push(unit.id);
  }
  // Layer visible bodies even in older snapshots with a missing riding link.
  const upperUnits = new Set();

  for (let y = 0; y < state.battle.board.height; y += 1) {
    for (let x = 0; x < state.battle.board.width; x += 1) {
      const key = `${x},${y}`;
      const index = y * boardWidth + x;
      const unitsHere = occupants.get(key) || [];
      const occupant = unitsHere.length > 1
        ? activeOccupantAt(x, y) || unitsHere.find(unit => !unit.banished) || unitsHere[0]
        : unitsHere[0];
      const ghostUnits = unitsHere.filter(unit => unit.banished);
      if (unitsHere.length > 1) {
        const visible = unitsHere.filter(u => !u.banished && !u.standable_terrain);
        const big = visible.filter(unitHasLargeFootprint);
        if (big.length && big.length < visible.length) {
          for (const u of visible) if (!big.includes(u)) upperUnits.add(u.id);
        }
      }
      const isBigRock = rocks.has(key);
      const cellEffects = fieldCellMap.get(key) || [];
      const fieldKey = cellEffects.length && JSON.stringify(cellEffects.map(effect =>
        [fieldEffectMarker(effect), effect.name, effect.description, effect.duration]));
      let cell = cellAt[index];
      const classes = ["cell"];
      if (!cell) {
        cell = cellAt[index] = document.createElement("button");
        cell.type = "button";
        cell.dataset.x = x;
        cell.dataset.y = y;
        cell.style.gridColumn = String(x + 1);
        cell.style.gridRow = String(y + 1);
        board.append(cell);
      } else if (cell.childElementCount) {
        const fields = fieldKey && paintedFields.get(cell.firstElementChild) === fieldKey;
        const token = unitsHere.length === 1 && !ghostUnits.length && paintedPieces.has(cell.lastElementChild);
        if ((fieldKey && !fields) || cell.childElementCount !== Number(fields) + Number(token)) {
          cell.replaceChildren();
        } else if (token) {
          stalePieces.add(cell.lastElementChild);
          classes.push("has-unit");
        }
      }
      if (walls.has(key)) classes.push("is-terrain-wall");
      if (isBigRock) classes.push("is-terrain-big-rock");
      if (preview.cellKeys.has(key)) classes.push("is-preview");
      if (preview.moveRoutes?.has(key)) classes.push("is-move-stop");
      if (preview.secondaryCellKeys.has(key)) classes.push("is-secondary");
      if (!move && preview.destinationCellKeys?.has(key)) classes.push("is-footprint-destination");
      const cellTarget = unitsHere.length > 1 && preview.targetIds.size
        ? skillTargetAtCell(activeAction, preview.targetIds, occupant, unitsHere) : occupant;
      const isTarget = cellTarget && preview.targetIds.has(cellTarget.id) && (!guide || preview.cellKeys.has(key));
      if (guide && isTarget) classes.push("is-attack-target");
      else if (guide && withinAttackGuide(guide, x, y)) classes.push("is-attack-reach");
      if (isTarget) classes.push("is-target");
      if (selectedCells.has(key)) classes.push("is-selected");
      if (sourceCells.has(key)) classes.push("is-chain-source");
      if (reactorCells.has(key)) classes.push("is-chain-reactor");
      if (cellEffects.length) classes.push("has-field-effect");
      // Leave a readable label at the start of each zone and on empty
      // squares. A repeated long label would cover the unit's name.
      if (occupant && cellEffects.length === 1) {
        const label = fieldEffectMarker(cellEffects[0]);
        if (label.length > 1 && [`${x-1},${y}`, `${x},${y-1}`].some(neighbor => {
          const first = fieldCellMap.get(neighbor)?.[0];
          return first && fieldEffectMarker(first) === label;
        })) classes.push("is-repeated-field");
      }
      const cellLabels = [`第 ${y + 1} 行，第 ${x + 1} 列`];
      if (aiPreviewKeys.has(key)) {
        classes.push("is-ai-preview");
        if (cell.dataset.aiPreview !== state.aiPreview.type) cell.dataset.aiPreview = state.aiPreview.type;
        if (aiCurrentKey === key) classes.push("is-ai-current");
        cellLabels.push("AI 预览 " + state.aiPreview.name);
      } else if (cell.dataset.aiPreview) delete cell.dataset.aiPreview;
      if (occupant) {
        const label = state.room ? battleSeatLabel(occupant.player_id, occupant) : `队伍 ${occupant.player_id}`;
        cellLabels.push(`${occupant.name}，${label}`);
        for (const attached of unitsHere) {
          if (carriers.get(attached.id) === occupant) cellLabels.push("附身者 " + attached.name);
        }
      } else cellLabels.push("空格");
      if (preview.cellKeys.has(key)) cellLabels.push("可选范围");
      const route = preview.moveRoutes?.get(key);
      if (route) cellLabels.push(`自动寻路，共 ${route.path.length} 步，消耗 ${route.cost} 移动力`);
      const expansion = preview.growth?.cells.get(key);
      if (expansion) {
        cellLabels.push("向" + expansion.choices.map(c => c.heading.name).join("或") + "扩展");
        classes.push("is-growth-option");
      }
      if (preview.placement) {
        const entries = preview.placement.cells.get(key);
        if (entries) {
          classes.push("is-placement-option");
          const labels = entries.map(entry => entry.label || (entry.unitId && unitById(entry.unitId)?.name)).filter(Boolean);
          if (labels.length) {
            cell.title = labels.join("、");
            cellLabels.push(cell.title);
          }
        }
        if (routeSteps.has(key)) {
          cell.dataset.routeStep = String(routeSteps.get(key));
          cellLabels.push(`已选第${routeSteps.get(key)}格`);
        }
      }
      if ((placementWidth > 1 || placementHeight > 1) && preview.cellKeys.has(key)) {
        cellLabels.push(`落点将占用 ${placementWidth}×${placementHeight} 格`);
      }
      if (isTarget) cellLabels.push(cellTarget === occupant ? "可选目标" : "可选目标 " + cellTarget.name);
      if (selectedCells.has(key)) cellLabels.push("当前选择");
      if (cellEffects.length) cellLabels.push("战场状态：" + cellEffects.map(effect =>
        [effect.name, effect.description].filter(Boolean).join("，")).join("；"));
      if (isBigRock) cellLabels.push("大石头地形");
      const label = cellLabels.join("；");
      if (cell.getAttribute?.("aria-label") !== label) cell.setAttribute?.("aria-label", label);
      if (typeof cell.setAttribute !== "function") cell.ariaLabel = label;

      if (fieldKey && !cell.firstElementChild) {
        const markerStack = document.createElement("div");
        markerStack.className = "cell-effects";
        paintedFields.set(markerStack, fieldKey);
        const marker = document.createElement("span");
        marker.className = "cell-effect-tag";
        marker.textContent = fieldEffectMarker(cellEffects[0]);
        if (cellEffects.length > 1) marker.textContent += "+" + (cellEffects.length - 1);
        markerStack.append(marker);
        cell.append(markerStack);
      }

      if (ghostUnits.length) {
        classes.push("has-ghost");
        const ghostStack = document.createElement("div");
        ghostStack.className = "ghost-stack";
        ghostUnits.forEach((ghostUnit) => {
          const ghost = document.createElement("div");
          ghost.className = `ghost-piece player-${ghostUnit.player_id} ${sideTone(ghostUnit.player_id)}`;
          ghost.textContent = `${ghostUnit.name} · 消失${ghostUnit.banish_turns_remaining > 0 ? `(${ghostUnit.banish_turns_remaining})` : ""}`;
          ghostStack.append(ghost);
        });
        cell.append(ghostStack);
      }

      const className = classes.join(" ");
      if (cell.className !== className) cell.className = className;
    }
  }

  if (placementWidth > 1 || placementHeight > 1) {
    const showPlacement = (anchor) => {
      for (const cell of cellAt) cell.classList.remove("is-footprint-destination");
      for (let dy = 0; dy < placementHeight; dy += 1) {
        for (let dx = 0; dx < placementWidth; dx += 1) {
          cellAt[(anchor.y + dy) * boardWidth + anchor.x + dx]?.classList.add("is-footprint-destination");
        }
      }
    };
    for (const anchor of selectedAction()?.preview?.cells || []) {
      const cell = cellAt[Number(anchor.y) * boardWidth + Number(anchor.x)];
      if (!cell) continue;
      cell.addEventListener("pointerenter", () => showPlacement(anchor));
      cell.addEventListener("focus", () => showPlacement(anchor));
      cell.addEventListener("pointerleave", () => {
        for (const boardCell of cellAt) boardCell.classList.remove("is-footprint-destination");
      });
      cell.addEventListener("blur", () => {
        for (const boardCell of cellAt) boardCell.classList.remove("is-footprint-destination");
      });
    }
  }

  const marchTraces = ensureArmyMarchPlayback();
  units
    .filter((unit) => unit.position && !unit.banished)
    .sort((left, right) => {
      const layerGap = boardPieceZIndex(left) - boardPieceZIndex(right);
      if (layerGap !== 0) return layerGap;
      return left.id.localeCompare(right.id);
    })
    .forEach((unit) => {
      const isStealthed = unit.statuses.some((status) => status.name === "隐身");
      const bounds = unitFootprintBounds(unit);
      const occupied = unitOccupiedCells(unit);
      const largeFootprint = unitHasLargeFootprint(unit);
      const mountedRider = Boolean(unit.mounted_on_unit_id);
      const riddenMount = (unit.ridden_by_unit_id || unit.ridden_by_unit_ids?.length)
        && units.some(other => other.position && !other.banished && other.mounted_on_unit_id === unit.id);
      const carrier = carriers.get(unit.id);
      const upper = !carrier && upperUnits.has(unit.id);
      const freeCell = largeFootprint && sharedBodyCell(unit, units);
      const marchCell = armyMarchCellForUnit(unit, marchTraces);
      const placeX = marchCell ? Number(marchCell.x) : bounds.minX;
      const placeY = marchCell ? Number(marchCell.y) : bounds.minY;
      const footprintCellsMarkup = largeFootprint
        ? `
          <div class="piece-footprint-cells" style="grid-template-columns: repeat(${bounds.width}, minmax(0, 1fr)); grid-template-rows: repeat(${bounds.height}, minmax(0, 1fr));">
            ${occupied.map((cell) => {
              const key = positionKey(cell);
              const classes = ["piece-footprint-cell"];
              if (bodySelectionActive && preview.cellKeys.has(key)) classes.push("is-body-selectable");
              if (bodySelectionActive && preview.secondaryCellKeys.has(key)) classes.push("is-body-selected");
              return `
                <span class="${classes.join(" ")}" style="grid-column: ${Number(cell.x) - bounds.minX + 1}; grid-row: ${Number(cell.y) - bounds.minY + 1};"></span>
              `;
            }).join("")}
          </div>
        `
        : "";
      const kind = soldierKindOf(unit);
      const standingOnTerrain = !largeFootprint && occupants.get(`${placeX},${placeY}`)?.some(
        (other) => !other.banished && other.id !== unit.id && other.standable_terrain,
      );
      const independent = mountedRider || upper || standingOnTerrain || Boolean(carrier);
      const attachedTarget = carrier && preview.targetIds.has(unit.id);
      const passThrough = carrier && state.selectedActionCode && !attachedTarget;
      const pieceClasses = [
        "piece",
        "board-piece",
        `player-${unit.player_id}`,
        sideTone(unit.player_id),
        largeFootprint ? "is-footprint" : "",
        mountedRider ? "is-mounted-rider" : "",
        upper ? "is-shared-occupant" : "",
        carrier ? "is-attached-unit" : "",
        attachments.has(unit.id) ? "has-attachment" : "",
        attachedTarget ? "is-attachment-target" : "",
        passThrough ? "is-attachment-pass" : "",
        freeCell ? "has-shared-cell" : "",
        standingOnTerrain ? "is-terrain-occupant" : "",
        isStealthed ? "is-stealthed" : "",
        kind ? "is-soldier" : "is-hero",
        kind === "arrow_tower" ? "is-structure is-arrow-tower" : "",
        kind === "cannon" ? "is-siege-engine is-cannon" : "",
        kind === "cannon" && siegeReloadState(unit) === "ready" ? "is-loaded" : "",
        state.room?.team_ids?.length ? `team-${unit.player_id}` : "",
      ].filter(Boolean).join(" ");

      const teamMark = state.room?.team_ids?.length && (state.room.seat_count > 2 || unit.player_id > 2)
        ? battleTeamLabel(unit.player_id)[0] : "";
      const hp = hpRatio(unit);
      const z = carrier ? 8 : upper ? 7 : boardPieceZIndex(unit);
      const hideMana = carrier || Boolean(kind) || (freeCell && !unit.mana && !unit.max_mana);
      const face = carrier
        ? '<b>附</b><span class="attachment-name">' + escapeStatusMarkup(unit.name.split("。").pop()) + '</span>'
        : pieceCoreMarkup(unit);
      const content = `
        ${footprintCellsMarkup}
        <div class="piece-ring ${isStealthed ? "is-stealthed" : ""}">
          ${kind && !carrier ? `<div class="piece-core">${face}</div>` : face}
        </div>
        ${hideMana ? "" : `
        <div class="${manaDisplayClass(unit)}" aria-label="魔力 ${trimNumber(unit.mana)} / ${unit.unbounded_mana ? "无上限" : trimNumber(unit.max_mana || unit.base_stats?.mana || unit.stats?.max_mana || unit.stats?.mana || unit.mana)} ">
          ${manaPipsMarkup(unit)}
        </div>`}
      `;
      const host = !largeFootprint && !independent ? cellAt[placeY * boardWidth + placeX] : null;
      // Keep transient ring animations alive across equal network snapshots.
      // Shared bodies and march overlays still rebuild with their live handlers.
      const previous = host?.lastElementChild;
      const prior = stalePieces.has(previous) && paintedPieces.get(previous);
      if (prior && prior.id === unit.id && prior.pieceClasses === pieceClasses && prior.teamMark === teamMark
          && prior.z === z && prior.content === content && prior.hp === hp && !riddenMount) {
        stalePieces.delete(previous);
        return;
      }
      const piece = document.createElement("div");
      piece.className = pieceClasses;
      piece.dataset.unitId = unit.id;
      if (teamMark) piece.dataset.teamMark = teamMark;
      if (carrier) {
        const siblings = attachments.get(carrier.id);
        piece.dataset.carrierId = carrier.id;
        piece.style.setProperty("--attach-count", String(siblings.length));
        piece.style.setProperty("--attach-slot", String(siblings.indexOf(unit.id)));
        piece.style.setProperty("--attach-hp", hpRatio(unit) * 100 + "%");
      }
      if (independent && !passThrough) {
        const role = carrier ? "附身者 " : mountedRider ? "骑手 " : "";
        piece.title = carrier ? `${unit.name} 附在 ${carrier.name} 身上` : `${mountedRider ? "骑手：" : ""}${unit.name}（点击选择）`;
        piece.setAttribute?.("role", "button");
        piece.setAttribute?.("aria-label", `选择${role}${unit.name}`);
        piece.tabIndex = 0;
        piece.addEventListener("pointerenter", (event) => {
          // A finger can cross a rider while painting a range. Only the
          // deliberate long-press gesture should inspect it in this case.
          if (event.pointerType === "touch" && state.selectedActionCode) return;
          setBoardHover(piece, { x: event.clientX, y: event.clientY });
          renderHoverCard();
        });
        piece.addEventListener("pointerleave", (event) => {
          if (event.pointerType === "touch" && state.selectedActionCode) return;
          setBoardHover(null);
          renderHoverCard();
        });
      }
      piece.dataset.footprintWidth = String(bounds.width);
      piece.dataset.footprintHeight = String(bounds.height);
      if (unit.position || marchCell) {
        // The top-left corner of a scattered footprint can be empty.
        const hitCell = !marchCell && freeCell && occupied.length < bounds.width * bounds.height
          ? freeCell : null;
        piece.dataset.x = String(hitCell?.x ?? placeX);
        piece.dataset.y = String(hitCell?.y ?? placeY);
      }
      piece.style.zIndex = String(z);
      if (freeCell) {
        // Only move the name and health ring, never the footprint or input cell.
        piece.style.setProperty("--body-cols", String(bounds.width));
        piece.style.setProperty("--body-rows", String(bounds.height));
        piece.style.setProperty("--face-col", String(freeCell.x - bounds.minX + 1));
        piece.style.setProperty("--face-row", String(freeCell.y - bounds.minY + 1));
      }
      piece.style.setProperty("--hp-angle", `${hp * 360}deg`);
      piece.innerHTML = content;
      if (host) {
        paintedPieces.set(piece, {id:unit.id, pieceClasses, teamMark, z, content, hp});
        piece.classList.add("is-in-cell");
        host.classList.add("has-unit");
        host.append(piece);
      } else {
        piece.style.gridColumn = `${placeX + 1} / span ${bounds.width}`;
        piece.style.gridRow = `${placeY + 1} / span ${bounds.height}`;
        (piecesLayer || board).append(piece);
      }
      if (riddenMount) {
        const percent = Math.round(hpRatio(unit) * 100);
        const badge = document.createElement("div");
        badge.className = "mount-health-badge";
        badge.dataset.unitId = unit.id;
        badge.textContent = `坐骑 ${percent}%`;
        badge.title = `${unit.name}：生命 ${trimNumber(unit.hp)} / ${trimNumber(unit.max_hp)}`;
        badge.setAttribute("aria-label", badge.title);
        // Prefer the mount's free cell, whichever end the rider occupied.
        const corner = freeCell || occupied.reduce((best, cell) =>
          cell.y > best.y || (cell.y === best.y && cell.x < best.x) ? cell : best, occupied[0] || unit.position);
        badge.style.gridColumn = `${placeX + 1 + (corner.x - bounds.minX)}`;
        badge.style.gridRow = `${placeY + 1 + (corner.y - bounds.minY)}`;
        badge.style.setProperty("--mount-health-ratio", `${percent}%`);
        (piecesLayer || board).append(badge);
      }
    });
  for (const node of stalePieces) {
    const host = node.parentElement;
    node.remove();
    if (!paintedPieces.has(host.lastElementChild)) host.classList.remove("has-unit");
  }
  applyBoardCamera();
  if (move && piecesLayer) {
    placeMovePanel = showLargeMove(move, board, piecesLayer, cellAt, boardWidth, () => {
      if (!canInteract() || !movePathSelection(selectedAction())) return;
      setStagedMovePath(move.chosen.slice(0, -1));
      render();
    });
  }
  if (restoreCell && canInteract()) {
    cellAt[Number(restoreCell.y) * boardWidth + Number(restoreCell.x)]?.focus({preventScroll: true});
  }
  restoreHoverFromPointer();
}

export function renderActionPanel() {
  const panel = $("action-panel");
  if (!panel) return;
  const allocation = promptAllocation(state.battle?.pending_damage_choice);
  if (allocation) {
    panel.dataset.viewKey = "";
    panel.textContent = canInteract() ? allocationHint(allocation) : "等待分配能力点数";
    return;
  }
  if (isBoardChoice(state.battle?.pending_damage_choice)) {
    panel.dataset.viewKey = "";
    panel.textContent = state.battle.pending_damage_choice.action_name || "选择格子";
    return;
  }
  const actor = selectedUnit();
  const actions = displayActions().filter(action => action.kind !== "chain_skip");
  const entries = actions.map(action => actionPresentation(action, actor));
  const reference = actions.some(action => action.kind === "skill") && actor?.raw_skill_text;
  const blockers = new Map();
  if (actor && !isChainMode() && !isDamageChoiceMode() && !isRespawnMode() && !isReplayMode()) {
    for (const action of bundleFor(actor.id)?.actions?.actions || []) {
      if (action.available || !action.disabled_reason || action.is_attack_variant) continue;
      if (!blockers.has(action.disabled_reason)) blockers.set(action.disabled_reason, []);
      blockers.get(action.disabled_reason).push(actionTitle(action) || action.name);
    }
  }
  const signature = JSON.stringify([canInteract(), actor?.id, state.selectedActionCode, state.effectSourceChoiceId,
    entries, reference, [...blockers], actions.map(action => action.effect_source_options)]);
  if (panel.dataset.viewKey === signature && panel.childElementCount) return;
  const scroll = panel.scrollTop;
  panel.dataset.viewKey = signature;
  panel.innerHTML = "";
  if (blockers.size) {
    const blocked = document.createElement("button");
    blocked.type = "button";
    blocked.className = "action-blocked";
    blocked.dataset.inspectStatus = actor.id;
    blocked.textContent = [...blockers].map(([reason, names]) => names.join("、") + "　" + reason).join("\n") + "\n查看状态来源 ›";
    panel.append(blocked);
  }
  if (!actions.length) {
    const empty = document.createElement("div");
    empty.className = "queue-item";
    empty.textContent = isReplayMode() ? "回放中" : "暂无可用动作";
    panel.append(empty);
    return;
  }

  actions.forEach((action, index) => {
    const btn = document.createElement("button");
    const entry = entries[index];
    const isSelected = state.selectedActionCode === action.code;
    const disabled = !canInteract();
    btn.type = "button";
    btn.className = `action-list-item ${isSelected ? "is-selected" : ""} ${disabled ? "is-disabled" : ""}`;
    btn.disabled = disabled;
    btn.innerHTML = `
      <div class="action-title">
        <span>${escapeStatusMarkup(entry.name)}</span>
        ${allowanceMarkup(entry)}
        <span>${escapeStatusMarkup(entry.timing)}</span>
      </div>
      <div class="action-meta">${escapeStatusMarkup(entry.meta)}</div>
      ${actionExplanationMarkup(entry)}
    `;
    bindActionButton(btn, action.code);
    if (entry.original && entry.supplement) {
      const group = document.createElement("div");
      group.className = "action-with-note";
      const note = document.createElement("details");
      note.innerHTML = `<summary>实战补充</summary><p>${escapeStatusMarkup(entry.supplement)}</p>`;
      group.append(btn, note);
      panel.append(group);
    } else {
      panel.append(btn);
    }
    for (const source of action.effect_source_options || []) {
      const sourceBtn = document.createElement("button");
      const sourceSelected = isSelected && state.effectSourceChoiceId === source.unit_id;
      sourceBtn.type = "button";
      sourceBtn.className = `action-list-item ${sourceSelected ? "is-selected" : ""} ${disabled ? "is-disabled" : ""}`;
      sourceBtn.disabled = disabled;
      sourceBtn.innerHTML = `<div class="action-title"><span>${escapeStatusMarkup(entry.name)} · ${escapeStatusMarkup(source.name)}来源</span><span>${escapeStatusMarkup(entry.timing)}</span></div><div class="action-meta">${escapeStatusMarkup(entry.meta)}</div><div class="action-desc">法师支付魔费和次数，使用法师位置与数值</div>`;
      bindActionButton(sourceBtn, action.code, source.unit_id);
      panel.append(sourceBtn);
    }
  });
  if (reference) {
    const details = document.createElement("details");
    details.className = "action-reference";
    details.innerHTML = `<summary>${escapeStatusMarkup(actor.name)} · 完整技能原文</summary><p>${escapeStatusMarkup(reference)}</p>`;
    panel.append(details);
  }
  panel.scrollTop = scroll;
}

function allowanceMarkup(entry) {
  return entry.allowance ? `<strong class="action-allowance">${escapeStatusMarkup(entry.allowance)}</strong>` : "";
}

function actionPresentation(action, actor) {
  const detail = actionWithSkillDetails(action, actor);
  const choice = action.kind === "damage_choice" && optionDetail(action, state.battle?.pending_damage_choice);
  if (choice?.kind === "trait") {
    return {code:action.code, name:action.name || choice.name, timing:"", cost:"", resources:"", meta:"",
      original:"", supplement:choice.description, allowance:"", wheelCost:"", remaining:"", hoverMeta:"",
      traitText:choice.description};
  }
  const name = actionTitle(detail) || actionLabel(detail);
  const timing = actionTimingLabel(detail);
  const { original, supplement } = actionSkillText(detail);
  let cost = "";
  let limit = "";
  if (detail.kind === "skill") {
    const payments = skillPaymentOptions(detail);
    const selected = payments?.find(option => option.code === stagedSkillPaymentCode(detail));
    if (selected?.label) cost = selected.label;
    else if (payments?.length || detail.mana_cost_text || detail.mana_cost != null) cost = actionManaLabel(detail);
    const payer = detail.mana_payer_unit_id && detail.mana_payer_unit_id !== actor?.id
      ? unitById(detail.mana_payer_unit_id) : null;
    if (payer && cost && detail.mana_cost > 0) cost += `（由${payer.name}支付）`;
    if (detail.max_uses_per_turn != null || detail.cooldown_turns || detail.window_total_uses != null) {
      limit = actionLimitLabel(detail);
    }
    if (Number.isFinite(detail.max_uses_per_battle)) {
      const total = detail.max_uses_per_battle + (detail.additional_battle_uses || 0);
      const left = Math.max(0, total - (detail.uses_this_battle || 0));
      limit = [limit, `本场剩余 ${left}/${total} 次`].filter(Boolean).join(" · ");
    }
  } else if (detail.kind === "attack") {
    cost = attackCostText(detail, actor);
  } else if (detail.kind === "move") {
    const steps = detail.preview?.selection?.max_steps;
    if (Number.isFinite(steps)) cost = `最多 ${steps} 格`;
  }
  const resources = [cost, limit].filter(Boolean).join(" · ");
  const meta = [actionTierLabel(detail), resources].filter(Boolean).join(" · ");
  const allowance = detail.preview?.resource_label
    || actionAllowance(detail, actor, detail.kind === "attack" ? bundleFor(actor?.id)?.actions?.attacks_left : null);
  const wheelCost = allowance.endsWith("步")
    ? (actor?.traits?.some(t => t.name === "以魔代步") ? "1 魔/步" : "可分段") : cost;
  const uses = detail.kind === "skill" ? skillRemaining(detail) : "";
  const remaining = [uses, detail.duration_text].filter(Boolean).join(" · ");
  const hoverMeta = uses ? [actionTierLabel(detail), cost].filter(Boolean).join(" · ") : meta;
  return { code: action.code, name, timing, cost, resources, meta, original, supplement, allowance, wheelCost, remaining, hoverMeta };
}

function actionExplanationMarkup({ original, supplement }) {
  if (original) return `<p class="action-desc"><b>技能原文</b>${escapeStatusMarkup(original)}</p>`;
  return supplement ? `<p class="action-desc">${escapeStatusMarkup(supplement)}</p>` : "";
}

function placeActionHover(btn) {
  const card = $("hover-card");
  const area = card?.offsetParent?.getBoundingClientRect();
  if (!area) return;
  const stage = $("board-stage").getBoundingClientRect();
  const rail = $("battle-right-rail");
  const viewport = wheelViewport(stage, rail?.classList.contains("is-open") && rail.getBoundingClientRect());
  const view = {left:stage.left, top:stage.top,
    right:stage.left + viewport.width, bottom:stage.top + viewport.height};
  const wheel = $("action-wheel");
  const anchor = (btn.closest("#action-wheel, #board-alert, #chain-response") || btn).getBoundingClientRect();
  const obstacles = [btn.getBoundingClientRect()];
  for (const node of [wheel, $("surrender-battle"), $("bp-focus"), $("board-alert"), $("chain-response"), $("selection-tools")]) {
    if (node?.offsetWidth) obstacles.push(node.getBoundingClientRect());
  }
  const marks = Array.from($("board").querySelectorAll("[data-aim]"), cell => cell.getBoundingClientRect());
  // With the wheel next to its unit, the closest tooltip slot can be
  // directly on the actor. Keep it clear even for skills without an aim.
  for (const piece of $("board-stage").querySelectorAll(".board-piece")) {
    const boxes = piece.dataset.unitId === state.selectedUnitId ? obstacles : marks;
    boxes.push(piece.getBoundingClientRect());
  }
  card.classList.toggle("aim-summary", Boolean(btn.closest("#battle-right-rail") && !card.querySelector(".choice-info")));
  // Keep long text scrollable on a phone, including after the finger lifts.
  card.style.setProperty("--reader-width", Math.max(100, view.right - view.left - 16) + "px");
  const sideGap = Math.max(anchor.left - view.left, view.right - anchor.right);
  const height = sideGap >= card.offsetWidth + 16 ? view.bottom - view.top
    : Math.max(anchor.top - view.top, view.bottom - anchor.bottom);
  card.style.setProperty("--reader-height", Math.max(90, Math.min(view.bottom - view.top - 16, height - 18)) + "px");
  const pos = actionHintPosition(view, anchor, obstacles, marks, card.offsetWidth, card.offsetHeight);
  card.classList.toggle("reader-scroll", card.scrollHeight > card.clientHeight + 1);
  card.style.setProperty("--action-hint-left", Math.round(pos.left - area.left) + "px");
  card.style.setProperty("--action-hint-top", Math.round(pos.top - area.top) + "px");
}

function bindReactionReader(btn, code) {
  bindChoiceButton(btn, () => {
    const action = actionByCode(code);
    if (!action) return null;
    const entry = actionPresentation(action, selectedUnit());
    const shield = shieldChoice(action, selectedUnit());
    return action.choice_detail || {kind:"skill", name:entry.name, description:shield?.effect || entry.original || entry.supplement,
      cost:entry.cost, remaining:[entry.remaining, shield?.label].filter(Boolean).join(" · ")};
  });
}

function bindChoiceButton(btn, read) {
  bindReader(btn, {
    detail: read,
    show: () => {
      setBoardHover(null);
      state.hoveredActionCode = "";
      renderHoverCard();
      placeActionHover(btn);
    },
    hide:renderHoverCard,
  });
}

function bindActionButton(btn, code, sourceId = "") {
  btn.dataset.actionCode = code;
  bindReader(btn, {
    show: () => {
      setBoardHover(null);
      state.hoveredActionCode = code;
      renderHoverCard();
      placeActionHover(btn);
      scheduleLessonCoach();
    },
    hide: () => {
      if (state.hoveredActionCode !== code) return;
      state.hoveredActionCode = "";
      renderHoverCard();
      scheduleLessonCoach();
    },
  });
  btn.addEventListener("click", () => {
    const live = actionByCode(code);
    // Touch can switch actions without a pointerleave on the last target.
    // Its old forecast must not reopen over the new skill's options.
    setBoardHover(null);
    if (closeActionSwitch() && state.selectedActionCode === code && btn.closest("#action-wheel")) {
      render();
      return;
    }
    if (live) onActionClick(live, sourceId);
  });
}

function previewAffectedUnits(action) {
  const preview = action.preview || {};
  const visible = unit => unit?.position && unit.alive !== false && !unit.destroyed && unitIsSelectableTarget(unit);
  const names = units => units.map(unit => unit.name).join("、");
  if (action.kind === "move") return { legal: "选择移动路径", affected: "移动自身" };

  // 蓝格可能是所有可选位置的并集。只有固定范围或已选定的格子才可统计覆盖单位。
  const pattern = patternSelection(action) && !(action.kind === "attack" && choicePatternSelection(action));
  const fixed = !actionNeedsTarget(action) || skillPaymentOnly(action);
  if (fixed && action.target_mode === "self") return { legal: "无需选择", affected: "自身" };
  if (pattern || fixed) {
    const legal = pattern ? "选择高亮范围" : "无需选择";
    const cells = pattern ? stagedPatternCells(action) : preview.cells || [];
    if (pattern && !patternSelectionCanComplete(action, cells)) return { legal, affected: "选定范围后显示" };
    const keys = positionsToSet(cells);
    const ids = new Set(preview.target_unit_ids || []);
    if (!keys.size && !ids.size) return { legal, affected: "不指定单位" };
    const covered = allUnits().filter(unit => visible(unit)
      && (!ids.size || ids.has(unit.id))
      && (!keys.size || unitOccupiedCells(unit).some(cell => keys.has(positionKey(cell)))));
    return { legal, affected: covered.length ? `范围内可见 ${covered.length} 个 · ${names(covered)}` : "范围内暂无可见单位" };
  }
  if (action.target_mode === "cell" || preview.cell_targeted_attack || skillPathSelection(action)) {
    return { legal: "选择高亮格", affected: "按落点结算" };
  }

  // 单体攻击的候选不是一次命中的名单。沿用棋盘当前阶段的合法目标和已选状态。
  const { targetIds, cellKeys } = currentPreview();
  const candidates = [...targetIds].map(unitById).filter(visible);
  const multi = multiUnitSelection(action);
  const legal = candidates.length
    ? `${multi ? "可多选" : "选一"} · ${names(candidates)}` : "暂无可见目标";
  const staged = multi ? stagedMultiTargetIds(action) : [
    stagedTarget()?.id || stagedUnitPathTargetId(action) || stagedUnitDirectionTargetId(action)
      || stagedOptionTargetId(action) || stagedCrowFormationTargetId(action),
  ];
  const chosen = candidates.filter(unit => staged.includes(unit.id));
  if (chosen.length) return { legal, affected: `已选 ${chosen.length} 个 · ${names(chosen)}`, target: chosen[0] };
  const aimId = action.kind === "attack" && state.hoveredBoardCell
    ? aimedAttackTarget(action, hoveredUnit(), state.hoveredBoardCell)?.id : state.hoveredUnitId;
  const target = !multi && candidates.find(unit => unit.id === aimId &&
    (!cellKeys.size || unitOccupiedCells(unit).some(cell => cellKeys.has(positionKey(cell)))));
  return { legal, affected: target ? `当前指向 · ${target.name}` : "尚未选定", target };
}

let forecastHoverId = "";

function forecastHoverKey() {
  return state.hoveredUnitId && state.hoveredBoardCell
    ? state.hoveredUnitId + "@" + positionKey(state.hoveredBoardCell) : state.hoveredUnitId;
}

export function renderActionForecast() {
  forecastHoverId = forecastHoverKey();
  const panel = $("action-forecast");
  if (!panel) return;
  const action = selectedAction();
  if (!action) {
    paintAttackPreview(null);
    panel.className = "action-forecast is-empty hidden";
    panel.replaceChildren();
    return;
  }
  panel.className = "action-forecast";
  const actor = selectedUnit();
  const { legal, affected, target } = previewAffectedUnits(action);
  const variant = action.attackVariants?.find(entry => entry.code === stagedAttackVariantCode(action));
  const attack = action.kind === "attack" ? variant || action : null;
  const info = attack && describeAttack(attack, actor, target, state.battle?.damage_rule);
  if (state.room?.tutorial?.lesson_id) scheduleLessonCoach();
  const quote = selectionOutcome(action, actor);
  if (info && quote?.cost) info.cost = quote.cost;
  paintAttackPreview(info, target);
  const entry = actionPresentation(variant || action, actor);
  const resources = quote?.cost || entry.resources || (action.kind === "skill" ? "见技能说明" : "按行动说明结算");
  let effect = entry.original || entry.supplement || "按行动说明结算";
  if (quote?.effect) effect = quote.effect + " · " + effect;
  if (info) {
    effect = info.amount ? `${info.name} 约 ${info.amount} 血（面板估算，实际伤害受连锁与特性影响）`
      : `${info.name} · ${info.result} · ${info.note}`;
  } else if (variant) {
    effect = variant.description || variant.name;
  } else if (action.kind === "move") {
    effect = "移动本身不造成伤害；路径上的进入/穿过效果仍会正常触发。";
  }
  const path = stagedMovePath(action);
  const destination = path[path.length - 1];
  const position = actor?.position;
  let finalPosition = Number.isFinite(position?.x) && Number.isFinite(position?.y)
    ? `保持在 (${position.x + 1}, ${position.y + 1})` : "不改变站位";
  if (action.kind === "move") {
    finalPosition = destination ? `(${destination.x + 1}, ${destination.y + 1})` : "选择路径后显示";
    const move = destination && unitHasLargeFootprint(actor) && currentPreview().largeMove;
    if (move) {
      const point = move.aim(move.head);
      finalPosition = move.canStop ? `定位格 (${point.x + 1}, ${point.y + 1})` : "仅可经过，请继续选路";
    }
  }
  panel.innerHTML = `
    <strong>${escapeStatusMarkup(entry.name)}</strong>
    <div class="action-forecast-row"><span>资源消耗</span><span>${escapeStatusMarkup(resources)}</span></div>
    <div class="action-forecast-row"><span>合法目标</span><span>${legal}</span></div>
    <div class="action-forecast-row"><span>预计效果</span><span>${escapeStatusMarkup(effect)}</span></div>
    <div class="action-forecast-row"><span>最终站位</span><span>${finalPosition}</span></div>
    <div class="action-forecast-row"><span>影响单位</span><span>${affected}</span></div>
  `;
}

function viewerMustCommand(unit) {
  // 操作轮只在「这一下必须由眼前这个人来选」时出现。
  // 技能写着速度 2，只说明它是被动或响应，不说明现在轮到你点。
  // 单位如果挂在 AI 席位上，就算跟你同队，也是电脑在下，不把选项摊出来。
  if (!unit || !state.battle || state.screen !== "battle" || isGameOver() || isReplayMode()) return false;
  const owner = (state.room?.seats || []).find((seat) => Number(seat.player_id) === Number(unit.owner_seat_id));
  if (owner && (owner.is_ai || owner.is_ai_controlled || owner.ai_takeover || owner.controller_type === "ai")) return false;
  if (isAiTakeover()) return false;
  const mine = owner
    ? Number(owner.player_id) === Number(viewerPlayerId())
    : canInteract() && Number(unit.player_id) === Number(viewerTeamId());
  if (!mine) return false;
  if (isDamageChoiceMode() || isRespawnMode() || isChainMode()) return true;
  return canInteract();
}

export { wheelViewport };

function renderActionWheel() {
  const layer = actionWheelLayer();
  if (!layer) return;
  function hideWheel() {
    layer.innerHTML = "";
    layer.dataset.viewKey = "";
  }
  const unit = selectedUnit();
  const actions = displayActions();
  const action = selectedAction();
  const targeting = Boolean(action && actionNeedsTarget(action));
  const switching = updateActionSwitch(targeting, actions);
  layer.classList.toggle("is-switching", switching);
  if (visibleChain()) return hideWheel();
  if ($("board-alert")?.classList.contains("is-immediate")) return hideWheel();
  if (!unit || !actions.length || !viewerMustCommand(unit)) return hideWheel();
  const promptedId = isDamageChoiceMode()
    ? state.battle.pending_damage_choice?.unit_id
    : isRespawnMode()
      ? currentRespawnPrompt()?.unit_id
      : isChainMode()
        ? state.battle.pending_chain?.current_unit_id
        : "";
  if (promptedId && unit.id !== promptedId) return hideWheel();
  if (targeting && !switching) return hideWheel();
  const stageRect = $("board-stage")?.getBoundingClientRect?.();
  const pivot = switching && $("switch-action").getBoundingClientRect();
  const bounds = pivot && stageRect ? {
    left:pivot.left-stageRect.left, right:pivot.right-stageRect.left,
    top:pivot.top-stageRect.top, bottom:pivot.bottom-stageRect.top,
  } : unitBoundsRelativeToStage(unit);
  if (!stageRect || !bounds || bounds.right < 0 || bounds.bottom < 0
      || bounds.left > stageRect.width || bounds.top > stageRect.height) return hideWheel();

  // Reserve room for the scrollbar on very short screens. Measure wrapped
  // button text once per layout, not on every pan or combat animation frame.
  const entries = actions.map(item => actionPresentation(item, unit));
  const gap = 6;
  const margin = 8;
  const dock = $("battle-right-rail");
  const drawer = dock?.classList.contains("is-open") && dock.getBoundingClientRect();
  const footer = $("surrender-battle")?.getBoundingClientRect?.();
  const view = wheelViewport(stageRect, drawer, footer?.width ? footer : $("bp-focus")?.getBoundingClientRect?.());
  if (Math.min(view.width, view.height) < margin * 2 + 44) return hideWheel();
  const available = Math.max(44, Math.floor(view.width) - margin * 2 - 10);
  const portrait = stageRect.height > stageRect.width;
  const desired = entries.length <= 3 && view.height >= 300 ? 1 : entries.length <= (portrait ? 5 : 8) ? 2 : 3;
  const columns = Math.max(1, Math.min(desired, entries.length, Math.floor((available + gap) / 104)));
  const longest = Math.max(...entries.map(entry => entry.name.length * 14
    + (entry.allowance ? entry.allowance.length * 9 + 6 : 0)));
  const buttonWidth = Math.min(entries.some(entry => entry.traitText) ? 220 : Math.max(102, Math.min(146, longest + 22)),
    Math.floor((available + gap) / columns) - gap);
  const enabled = canInteract();
  const signature = JSON.stringify([unit.id, enabled, state.selectedActionCode, columns, buttonWidth,
    entries.map(({code, name, timing, wheelCost, allowance, traitText}) => [code, name, timing, wheelCost, allowance, traitText])]);
  if (signature !== layer.dataset.viewKey) {
    layer.innerHTML = "";
    layer.dataset.viewKey = signature;
    layer.scrollTop = 0;
    const buttons = entries.map((entry, index) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.disabled = !enabled && actions[index].kind !== "chain_skip";
      btn.className = `action-btn ${state.selectedActionCode === entry.code ? "is-selected" : ""}`;
      btn.style.width = `${buttonWidth}px`;
      btn.style.left = `${(index % columns) * (buttonWidth + gap)}px`;
      const price = entry.wheelCost ? `<span>${escapeStatusMarkup(entry.wheelCost)}</span>` : "";
      const long = entry.name.length * 14 > buttonWidth - 14;
      const caption = entry.traitText
        ? `<small class="trait-option-text">${escapeStatusMarkup(entry.traitText)}</small>`
        : `<small><span>${escapeStatusMarkup(entry.timing)}</span>${price}</small>`;
      btn.innerHTML = `<span class="action-btn__heading${long ? " is-long" : ""}"><span class="action-btn__name">${escapeStatusMarkup(entry.name)}</span>${allowanceMarkup(entry)}</span>${caption}`;
      bindActionButton(btn, entry.code);
      layer.append(btn);
      return btn;
    });
    const heights = buttons.map(btn => btn.offsetHeight || 48);
    layer.dataset.rowHeight = String(Math.max(...heights));
    let top = 0;
    for (let first = 0; first < buttons.length; first += columns) {
      const height = Math.max(...heights.slice(first, first + columns));
      buttons.slice(first, first + columns).forEach(btn => {
        btn.style.top = `${top}px`;
        btn.style.height = `${height}px`;
      });
      top += height + gap;
    }
    layer.dataset.contentHeight = String(top - gap);
    layer.onwheel = event => {
      if (layer.scrollHeight > layer.clientHeight) event.stopPropagation();
    };
    layer.onpointerdown = event => {
      // Dragging the gutter between rows must not start a board pan.
      if (event.target === layer) event.stopPropagation();
    };
  }
  const localBox = node => {
    const rect = node.getBoundingClientRect();
    return {left: rect.left - stageRect.left, top: rect.top - stageRect.top,
      right: rect.right - stageRect.left, bottom: rect.bottom - stageRect.top};
  };
  const boardBox = localBox($("board"));
  // An open bottom drawer leaves little room on portrait phones. Use the
  // clear strip above the grid if it fits at least one complete row.
  const naturalHeight = Number(layer.dataset.contentHeight);
  const rowHeight = Number(layer.dataset.rowHeight);
  const topSpace = Math.floor(boardBox.top) - margin * 2;
  const sheet = drawer?.height && drawer.top > stageRect.top && drawer.top < stageRect.bottom;
  const above = !switching && sheet && topSpace >= rowHeight
    && topSpace < naturalHeight && boardBox.bottom + naturalHeight + margin * 2 > view.height;
  const tray = sheet ? Math.max(rowHeight + gap, Math.floor(view.height / 2)) : naturalHeight;
  // On a short phone prefer scrolling a long list to covering the unit or
  // dropping the last skill on the surrender/focus buttons.
  const besideUnit = Math.max(bounds.top, view.height - bounds.bottom) - margin * 2;
  const maxTray = portrait && !sheet && besideUnit > rowHeight + gap ? besideUnit : view.height - margin * 2;
  const clusterHeight = Math.min(above ? topSpace : tray, naturalHeight, Math.floor(maxTray));
  const clusterWidth = columns * (buttonWidth + gap) - gap + (clusterHeight < naturalHeight ? 10 : 0);
  layer.classList.toggle("is-scrollable", clusterHeight < naturalHeight);
  const obstacles = Array.from($("board-stage").querySelectorAll(".board-piece"), node => {
    const box = localBox(node);
    box.top -= 20; // Status markers are positioned after the board is painted.
    return box;
  });
  for (const control of document.querySelectorAll(".battle-surrender:not(.hidden), #bp-focus, .tutorial-guide:not(.hidden)")) {
    if (control.offsetWidth) obstacles.push(localBox(control));
  }
  if (switching) {
    obstacles.push(localBox($("selection-tools")));
    const menu = $("board-alert");
    if (menu?.classList.contains("is-choice-panel")) obstacles.push(localBox(menu));
  }
  const stops = wheelAvoidCells(actions, unit);
  const floor = stops.size ? Array.from($("board").querySelectorAll(".cell"))
    .filter(cell => stops.has(cell.dataset.x + "," + cell.dataset.y)).map(localBox) : [];
  // On tall phones the switch button may be above the board. Use the open
  // strip beneath it instead of covering the very units being targeted.
  const below = switching && portrait && boardBox.bottom + clusterHeight + 2 * margin <= view.height;
  const chosen = actionWheelPosition(above ? {...view, height:topSpace + margin * 2} : view,
    below ? {...bounds, top:boardBox.bottom, bottom:boardBox.bottom} : bounds, boardBox, obstacles,
    clusterWidth, clusterHeight, margin, floor);
  layer.style.width = `${clusterWidth}px`;
  layer.style.height = `${clusterHeight}px`;
  layer.style.left = `${chosen.left}px`;
  layer.style.top = `${chosen.top}px`;
}

export function renderBoardOverlays() {
  paintEnemyRange();
  renderBattleVfx();
  const directions = viewerMustCommand(selectedUnit()) && renderDirectionPicker((action, field) => {
    if (!action) return "";
    return field === "pattern" && action.kind === "attack" ? attackVariantButtons(action) : paymentChoices(action);
  }, onActionClick);
  if (!directions) {
    const alert = $("board-alert");
    if (alert?.classList.contains("direction-picker")) {
      $("board-pieces")?.querySelector(".direction-layer")?.remove();
      alert.style.removeProperty("left");
      alert.style.removeProperty("top");
      delete alert.dataset.pickerKey;
    }
    renderBoardAlert();
    layoutBoardChoices(alert);
  }
  renderActionWheel();
  const chain = visibleChain();
  const reaction = chain && canInteract() ? selectedAction() : null;
  renderChainBoard(chain, reaction, {targeting:actionNeedsTarget(reaction), target:state.stagedPayload?.chainTarget});
  placeAttackPreview();
  renderSelectionTools();
  scheduleLessonCoach();
  if ($("battle-readouts")?.childElementCount) positionCombatCues("battle-readouts");
}

export function scheduleBoardOverlayRender() {
  function refreshOverlays() {
    renderBoardOverlays();
    const reader = activeReader();
    if (reader) {
      placeActionHover(reader.button);
      return;
    }
    if (turnHoverId() || state.hoveredUnitId) {
      restoreHoverFromPointer();
      renderHoverCard();
    }
  }
  if (ui.boardOverlayRenderHandle && typeof window.cancelAnimationFrame === "function") {
    window.cancelAnimationFrame(ui.boardOverlayRenderHandle);
  }
  if (typeof window.requestAnimationFrame === "function") {
    ui.boardOverlayRenderHandle = window.requestAnimationFrame(() => {
      ui.boardOverlayRenderHandle = 0;
      refreshOverlays();
    });
    return;
  }
  refreshOverlays();
}

function escapeStatusMarkup(value) {
  return value.replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function renderActionHoverCard(action, aim) {
  const entry = actionPresentation(action, selectedUnit());
  const info = optionDetail(action, state.battle.pending_damage_choice);
  if (info && action.kind === "damage_choice") return choiceMarkup(info, escapeStatusMarkup);
  const quote = selectionOutcome(action, selectedUnit());
  const meta = quote?.cost?.includes("→") && entry.cost
    ? entry.hoverMeta.replace(entry.cost, () => quote.cost) : entry.hoverMeta;
  const target = actionNeedsTarget(action) ? "需要选取目标" : "无需额外目标";
  const risk = aim?.risks?.size ? '<span class="aim-risk">敌方普攻射程</span>' : "";
  const guide = attackGuide(action);
  const sources = action.kind === "attack" && entry.allowance && bundleFor(selectedUnit()?.id)?.actions?.attack_sources;
  const bonus = sources?.length ? sources.map(s => s.name + " " + (s.delta > 0 ? "+" : "") + s.delta).join("、") : "";
  // A live use count is already shown above the text. Keep the resource
  // projection in the confirmation strip instead of repeating it here.
  const effect = entry.remaining && /^本(回合|场) .*→.*次$/.test(quote?.effect) ? "" : quote?.effect;
  const note = [guide && "射程 " + guide.reach, aim?.hint, effect, bonus].filter(Boolean).join(" · ") || target;
  const simple = aim && !entry.original && ["普通移动。", "普通攻击。"].includes(entry.supplement);
  const shortcut = aim?.tone === "move" ? '<small class="aim-more">按住 Shift 看全场射程</small>' : "";
  return `
    <strong>${escapeStatusMarkup(entry.name)}</strong>
    <p class="action-meta">${escapeStatusMarkup(meta)} · ${escapeStatusMarkup(entry.timing)}</p>
    ${entry.remaining ? `<div class="choice-remaining">${escapeStatusMarkup(entry.remaining)}</div>` : ""}
    ${simple ? "" : actionExplanationMarkup(entry)}
    ${info ? choiceMarkup(info, escapeStatusMarkup) : ""}
    <p class="action-target-note">${escapeStatusMarkup(note)}${risk}${shortcut}${entry.original && entry.supplement ? '<span class="aim-supplement"> · 实战补充见「行动」</span>' : ""}</p>
  `;
}

function chainQueuedActionSummary(chain) {
  return chain?.queued_action_effect_summary || chain?.queued_action?.description || "\u539f\u52a8\u4f5c\u5c06\u6309\u539f\u58f0\u660e\u7ee7\u7eed\u7ed3\u7b97\u3002";
}

export function chainQueuedActionPrompt(chain) {
  if (!chain?.queued_action?.actor_id || !unitById(chain.queued_action.actor_id)) return "来源未公开";
  // The raw summary can contain a pre-filtered list including invisible units.
  const summary = chainQueuedActionSummary(chain).split("影响单位：")[0].trim();
  const gravityPayload = chain?.queued_action?.payload;
  const gravityResult = typeof gravityPayload?.chain_prompt_prefix === "string"
    ? gravityPayload.chain_prompt_prefix
    : "";
  if (summary && summary.startsWith("\u3010")) return `${gravityResult}${summary}`;
  const actionName = chain?.queued_action?.display_name || "\u539f\u52a8\u4f5c";
  return `\u3010${actionName}\u3011：${gravityResult}${summary}`;
}

function restoreHoverFromPointer() {
  const pointer = state.hoverPointer;
  if (!pointer || state.screen !== "battle" || !state.battle) return;
  const hit = document.elementFromPoint(pointer.x, pointer.y);
  const cell = hit instanceof Element ? hit.closest(".cell") : null;
  const board = $("board");
  const piece = hit instanceof Element ? hit.closest(".board-piece[role=button]") : null;
  setBoardHover(piece || (cell && board?.contains(cell) ? cell : null), pointer);
}

export function renderHoverCard() {
  paintHoverCard();
  syncAdviceHover();
}

function paintHoverCard() {
  if (state.selectedActionCode && forecastHoverKey() !== forecastHoverId) renderActionForecast();
  const card = $("hover-card");
  const reader = activeReader();
  const choice = state.screen === "battle" && reader?.detail?.();
  const unit = !choice && (unitById(turnHoverId()) || hoveredUnit());
  markTurnUnit(unit?.id);
  const action = !unit && state.screen === "battle" && state.hoveredActionCode
    ? actionByCode(state.hoveredActionCode) : null;
  const aim = paintAim(action);
  if (unit && state.battle && state.screen === "battle") {
    card.dataset.viewKey = "";
    // The explicit inspection already has its own dossier and speaker. Keep
    // the range on the board without opening a duplicate hover dossier.
    const dossier = !state.rightRailCollapsed && state.battleDockTab === "info" && inspectedUnit()?.id === unit.id;
    renderTacticalPeek(unit, visibleTurns(), dossier);
    return;
  }
  if (!action && !choice && retainTacticalPeek()) return;
  clearTacticalPeek();
  if ((!action && !choice) || !state.battle || state.screen !== "battle") {
    card.classList.add("is-empty");
    card.classList.remove("aim-summary", "reader-scroll", "reader-touch");
    card.dataset.viewKey = "";
    card.innerHTML = "";
    return;
  }
  card.classList.remove("is-empty");
  if (reader?.touch) card.classList.add("reader-touch");
  else card.classList.remove("reader-touch");
  const markup = choice ? choiceMarkup(choice, escapeStatusMarkup) : renderActionHoverCard(action, aim);
  if (card.dataset.viewKey === markup) return;
  card.dataset.viewKey = markup;
  card.innerHTML = markup;
  if (action) placeTrainingTip(card,actionTip(action,selectedUnit()));
  card.scrollTop = 0;
}

function tooltipNode() {
  return $("control-tooltip");
}

export function hideTooltip() {
  const node = tooltipNode();
  if (!node) return;
  node.classList.add("hidden");
  node.textContent = "";
}

export function showTooltip(text, pointer) {
  const node = tooltipNode();
  if (!node || !text || !pointer) return;
  node.textContent = text;
  node.classList.remove("hidden");
  const x = Math.min(window.innerWidth - 16, pointer.x + 12);
  const y = Math.min(window.innerHeight - 16, pointer.y + 12);
  node.style.left = `${x}px`;
  node.style.top = `${y}px`;
}

function simulationPendingAction() {
  return state.room?.simulation?.pending_action || null;
}

function actionPreviewCells(meta, battleState) {
  const fromPath = normalizedPatternCells(Array.isArray(meta?.path) ? meta.path : []);
  if (fromPath.length) return fromPath;
  const fromCells = normalizedPatternCells(Array.isArray(meta?.cells) ? meta.cells : []);
  if (fromCells.length) return fromCells;
  const targetIds = Array.isArray(meta?.target_unit_ids) ? meta.target_unit_ids : [];
  return targetIds
    .map((id) => (battleState?.units || []).find((unit) => unit.id === id))
    .filter((unit) => unit?.position)
    .flatMap((unit) => unitOccupiedCells(unit));
}

export function syncAiPreview(previousBattle, nextBattle) {
  const meta = simulationPendingAction();
  if (!meta?.actor_is_ai || state.replayMode) {
    state.aiPreview = null;
    return;
  }
  const battleState = nextBattle || previousBattle || state.liveBattle || state.battle;
  const previewCells = actionPreviewCells(meta, battleState);
  // Unit-only targeting has no server selection frame. These IDs were
  // filtered for this viewer, and are resolved against the public board.
  const targetsOnly = !meta.path?.length && !meta.cells?.length && meta.target_unit_ids?.length;
  state.aiPreview = {
    id: Number(meta?.id || 0),
    type: meta.action_type || "action",
    name: meta.display_name || "行动",
    cells: previewCells,
    visibleCount: targetsOnly ? previewCells.length : Math.max(0, Math.min(previewCells.length, Number(meta.visible_count || 0))),
  };
}

export function renderSidebarPanels() {
  const dock = $("battle-right-rail");
  if (!dock) return;
  const legend = $("battle-team-legend");
  if (legend) {
    legend.replaceChildren();
    for (const team of roomTeamIds(state.room)) {
      const row = document.createElement("span");
      const dot = document.createElement("i");
      dot.className = `dot team-${team}`;
      const names = (state.room.seats || []).filter(seat => Number(seat.team_id) === team)
        .map(seat => `${seat.player_id} · ${seat.name || "未命名"}`).join("、");
      const eliminated = state.battle?.living_teams && !state.battle.living_teams.includes(team);
      row.append(dot, `${battleTeamLabel(team)}${eliminated ? "（已出局）" : ""}　${names}`);
      legend.append(row);
    }
  }
  const open = !state.rightRailCollapsed;
  const close = $("close-unit-details");
  if (close) close.textContent = isChainMode() ? "返回连锁" : state.selectedActionCode ? "返回选取" : "收起详情";
  const army = state.battle?.army;
  const hasAnyArmy = Object.values(army?.has_army || {}).some(Boolean);
  const armyTab = dock.querySelector('[data-battle-tab="army"]');
  if (armyTab) {
    armyTab.classList.toggle("hidden", !hasAnyArmy);
  }
  if (!hasAnyArmy && state.battleDockTab === "army") {
    state.battleDockTab = "info";
  }
  dock.classList.toggle("is-open", open);
  dock.classList.toggle("is-collapsed", !open);
  dock.querySelectorAll("[data-battle-tab]").forEach((button) => {
    const active = open && button.getAttribute("data-battle-tab") === (state.battleDockTab || "info");
    button.classList.toggle("is-active", active);
    button.setAttribute("aria-selected", active ? "true" : "false");
  });
  dock.querySelectorAll("[data-battle-page]").forEach((page) => {
    page.classList.toggle("hidden", page.getAttribute("data-battle-page") !== (state.battleDockTab || "info"));
  });
  const toggle = $("toggle-right-rail");
  if (toggle) {
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    toggle.textContent = open ? "›" : "‹";
    toggle.title = open ? "收起操作面板" : "展开操作面板";
  }
  const lobbyBtn = $("return-room-lobby");
  if (lobbyBtn) {
    const campaignBattle = isCampaignBattleLaunch();
    lobbyBtn.textContent = state.room?.tutorial || state.room?.practice ? "返回教学" : campaignBattle ? "返回战役" : "房间大厅";
    lobbyBtn.classList.toggle("hidden", !hasRoom());
  }
  const takeoverPanel = $("ai-takeover-panel");
  const takeoverBtn = $("ai-takeover-toggle");
  if (takeoverPanel) {
    const tutorial = state.room?.experience_kind === "tutorial" || state.room?.practice;
    const visible = Boolean(
      hasRoom()
      && hasBattle()
      && !isGameOver()
      && !isReplayMode()
      && !tutorial
      && viewerPlayerId()
    );
    takeoverPanel.classList.toggle("hidden", !visible);
  }
  if (takeoverBtn) {
    const active = isAiTakeover();
    takeoverBtn.textContent = active ? "停止接管" : "让 AI 接管";
    takeoverBtn.classList.toggle("is-active", active);
    takeoverBtn.setAttribute("aria-pressed", active ? "true" : "false");
  }
  const heroStyle = $("ai-hero-style");
  const armyStyle = $("ai-army-style");
  const seat = (state.room?.seats || []).find((item) => item.player_id === viewerPlayerId());
  if (heroStyle) {
    heroStyle.value = seat?.hero_ai_style || state.room?.viewer_hero_ai_style || "follow";
  }
  if (armyStyle) {
    armyStyle.value = seat?.army_ai_style || state.room?.viewer_army_ai_style || "seek";
  }
}

export function renderSelectedCard() {
  const panel = $("selected-card");
  const unit = inspectedUnit();
  if (!unit) {
    delete panel.dataset.unitId;
    panel.className = "selected-card is-empty";
    renderHeroAdvice(null);
    panel.textContent = isGameOver()
      ? `${battleWinnerLabel(state.battle, state.room)} 已获胜。`
      : "";
    return;
  }
  const inspectRelated = id => {
    const other = unitById(id);
    if (!other) return;
    inspectBoardUnit(other);
    render();
  };
  renderUnitDetails(unit, {...unitDetailOptions(unit), inspectRelated});
  renderHeroAdvice(unit, inspectRelated);
}

function unitDetailOptions(unit) {
  return {
    tone: sideTone(unit.player_id),
    reload: unit.siege_reload_cycle ? siegeReloadLabel(siegeReloadState(unit), unit) : "",
    describe: actionPresentation,
  };
}

export function roomStateLabel(room) {
  if (!room) return "";
  if (room.status === "battle") return "\u5bf9\u6218\u4e2d";
  if (room.status === "finished") return "\u5df2\u7ed3\u675f";
  if (room.can_join) return "\u53ef\u52a0\u5165";
  if (room.is_full) return "\u5df2\u6ee1";
  return "\u5927\u5385\u4e2d";
}

function armyKindGroups(army, teamId) {
  const own = army?.present_kinds?.[teamId] || [];
  const ownStructures = army?.structures?.[teamId] || [];
  if (own.length || ownStructures.length) {
    return [{ teamId, kinds: own, own: true }];
  }
  const groups = [];
  for (const playerId of Object.keys(army?.has_army || {}).map(Number)) {
    const kinds = army?.present_kinds?.[playerId] || [];
    if (kinds.length || army?.structures?.[playerId]?.length) {
      groups.push({ teamId: playerId, kinds, own: false });
    }
  }
  return groups;
}

function armyKindCommand(army, teamId, kind) {
  return army?.orders?.[teamId]?.[kind] || {
    order: "advance",
    direction: teamId === 2 ? "W" : "E",
    stride: "full",
  };
}

export function renderBattleTurnBanner() {
  const banner = $("battle-turn-banner");
  if (!banner) return;
  const battle = state.battle;
  const lesson = tutorialState();
  const visible = hasBattle() && (isReplayMode() || (!isGameOver() && !(lesson?.lesson_id && lesson.completed_at)));
  banner.classList.toggle("hidden", !visible);
  banner.replaceChildren();
  if (!visible) return;
  const [turn] = visibleTurns();
  const completed = Number(battle?.completed_turns || 0);
  const turnIndex = Math.max(1, Number(battle?.turn_number || completed + 1 || 1));
  const limit = Number(battle?.turn_timeout_limit || 0);
  const progress = battleRoundProgress(battle);
  const turnLabel = limit > 0 ? `第 ${turnIndex}/${limit} 回合` : `第 ${turnIndex} 回合`;
  const round = document.createElement("span");
  round.className = "battle-turn-banner__round";
  if (progress) round.dataset.roundLimit = String(progress.limit);
  if (isGameOver()) {
    round.textContent = `终局 · ${progress?.label || turnLabel}`;
    banner.append(round);
    return;
  }
  round.textContent = progress ? `${progress.label} · ${progress.countdown}` : turnLabel;
  if (!turn?.teamId) {
    banner.append(round, "，当前行动者未公开");
    return;
  }
  const tag = document.createElement("span");
  tag.className = `battle-turn-banner__player team-${turn.teamId}`;
  tag.textContent = battleSeatLabel(turn.teamId, unitById(turn.unitId));
  const subject = document.createElement("span");
  subject.className = "battle-turn-banner__subject";
  subject.textContent = `的${turn.name}${battle.control_handoff_unit_id ? "（控制权交接）" : ""}回合`;
  banner.append(round, "，当前", tag, subject);
}

export function renderArmyOrderBar() {
  const panel = $("army-order-panel");
  if (!panel) return;
  const army = state.battle?.army;
  const teamId = viewerTeamId();
  const hasAnyArmy = Object.values(army?.has_army || {}).some(Boolean);
  if (!hasAnyArmy) {
    panel.replaceChildren();
    return;
  }
  const groups = armyKindGroups(army, teamId);
  const canCommandOwn = Boolean(
    hasBattle()
    && !isGameOver()
    && !isReplayMode()
    && !isAiTakeover()
    && teamId
    && army?.has_army?.[teamId]
    && state.playerToken
  );
  const orders = army?.order_options || [
    { code: "advance", name: "进军" },
    { code: "seek", name: "寻敌" },
    { code: "hold", name: "固守" },
    { code: "retreat", name: "后撤" },
  ];
  const directions = army?.direction_options || [
    { code: "NW", name: "西北" }, { code: "N", name: "北" }, { code: "NE", name: "东北" },
    { code: "W", name: "西" }, { code: "E", name: "东" },
    { code: "SW", name: "西南" }, { code: "S", name: "南" }, { code: "SE", name: "东南" },
  ];
  panel.replaceChildren();
  const lead = document.createElement("div");
  lead.className = "army-order-panel__lead";
  lead.textContent = isAiTakeover()
    ? "AI 接管中，军队指令由 AI 调整。停止接管后可以再改。"
    : canCommandOwn
      ? "同一兵种共用一套全局指令。进军沿所选朝向走；后撤沿反方向走；寻敌则每人朝最近的敌人走。"
      : "士兵按各兵种指令行动。进军沿所选朝向走；后撤沿反方向走；寻敌则每人朝最近的敌人走。";
  panel.append(lead);
  groups.forEach((group) => {
    const canCommand = canCommandOwn && group.own;
    if (groups.length > 1 || !group.own) {
      const heading = document.createElement("div");
      heading.className = "army-order-panel__side";
      heading.textContent = battleTeamLabel(group.teamId);
      panel.append(heading);
    }
    group.kinds.forEach((item) => {
      const command = armyKindCommand(army, group.teamId, item.kind);
      const card = document.createElement("section");
      card.className = `army-order-card${canCommand ? "" : " is-readonly"}`;
      const title = document.createElement("div");
      title.className = "army-order-card__title";
      title.textContent = `${item.name} ×${item.count}`;
      card.append(title);
      if (item.kind === "cannon") {
        const note = document.createElement("div");
        note.className = "army-order-card__note";
        note.textContent = "不动则自动装填；装填完毕后移动结束仍可开炮。无法对范 1 开火，伤害不分敌我。";
        card.append(note);
        const ammoOptions = army?.ammo_options?.[group.teamId] || [{ id: "shell", name: "炮弹", splash: 0 }];
        if (ammoOptions.length) {
          const ammoGroup = document.createElement("div");
          ammoGroup.className = "army-order-card__ammo";
          ammoOptions.forEach((option) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = `army-order-card__ammo-btn${(command.ammo || "shell") === option.id ? " is-active" : ""}`;
            button.textContent = option.name || option.id;
            button.title = `溅射 ${option.splash || 0}`;
            button.disabled = !canCommand;
            button.addEventListener("click", () => {
              if (!canCommand || (command.ammo || "shell") === option.id) return;
              setArmyOrder(command.order, command.direction, group.teamId, item.kind, command.stride, option.id);
            });
            ammoGroup.append(button);
          });
          card.append(ammoGroup);
        }
      }
      const orderGroup = document.createElement("div");
      orderGroup.className = "army-order-card__orders";
      orders.forEach((option) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `army-order-card__order${command.order === option.code ? " is-active" : ""}`;
        button.textContent = option.name;
        button.disabled = !canCommand;
        button.addEventListener("click", () => {
          if (!canCommand || command.order === option.code) return;
          setArmyOrder(option.code, command.direction, group.teamId, item.kind, command.stride, command.ammo);
        });
        orderGroup.append(button);
      });
      card.append(orderGroup);
      if (command.order !== "hold" && command.order !== "seek") {
        const dirGroup = document.createElement("div");
        dirGroup.className = "army-order-card__dirs";
        ["NW", "N", "NE", "W", "", "E", "SW", "S", "SE"].forEach((code) => {
          if (!code) {
            const spacer = document.createElement("span");
            spacer.className = "army-order-card__dir is-blank";
            dirGroup.append(spacer);
            return;
          }
          const option = directions.find((entry) => entry.code === code);
          const button = document.createElement("button");
          button.type = "button";
          button.className = `army-order-card__dir${command.direction === code ? " is-active" : ""}`;
          button.textContent = option?.name || code;
          button.title = option?.name || code;
          button.disabled = !canCommand;
          button.addEventListener("click", () => {
            if (!canCommand || command.direction === code) return;
            setArmyOrder(command.order, code, group.teamId, item.kind, command.stride, command.ammo);
          });
          dirGroup.append(button);
        });
        card.append(dirGroup);
        const strideBtn = document.createElement("button");
        strideBtn.type = "button";
        strideBtn.className = `army-order-card__stride${command.stride === "step" ? " is-active" : ""}`;
        strideBtn.textContent = command.stride === "step" ? "逐步：开" : "逐步：关";
        strideBtn.title = "开启后每次军队回合只走一格";
        strideBtn.disabled = !canCommand;
        strideBtn.addEventListener("click", () => {
          if (!canCommand) return;
          setArmyOrder(
            command.order,
            command.direction,
            group.teamId,
            item.kind,
            command.stride === "step" ? "full" : "step",
            command.ammo,
          );
        });
        card.append(strideBtn);
      }
      panel.append(card);
    });
    (army?.structures?.[group.teamId] || []).forEach((item) => {
      const card = document.createElement("section");
      card.className = "army-order-card is-readonly is-structure";
      const title = document.createElement("div");
      title.className = "army-order-card__title";
      title.textContent = `${item.name} ×${item.count}`;
      const note = document.createElement("div");
      note.className = "army-order-card__note";
      note.textContent = "自动射击 · 无法移动 · 需火炮摧毁";
      card.append(title, note);
      panel.append(card);
    });
  });
}

export function renderUnitStrip() {
  const strip = $("unit-strip");
  const label = $("unit-strip-label");
  strip.innerHTML = "";
  if (isGameOver()) {
    label?.classList.add("hidden");
    const item = document.createElement("div");
    item.className = "queue-item";
    item.textContent = "对局已结束";
    strip.append(item);
    return;
  }
  const bundles = activeBundles();
  const activeId = state.battle?.control_handoff_unit_id || state.battle?.active_turn_unit_id;
  // Keep the selector for summons, instant skills and secondary actors.
  strip.classList.toggle("has-switch", bundles.length > 1 || (bundles.length === 1 && bundles[0].unit_id !== activeId));
  label?.classList.toggle("hidden", !bundles.length);
  bundles.forEach((entry) => {
    const unit = unitById(entry.unit_id);
    if (!unit) return;
    const btn = document.createElement("button");
    btn.className = `unit-chip ${state.selectedUnitId === unit.id ? "is-selected" : ""}`;
    btn.dataset.unitId = unit.id;
    btn.disabled = !canInteract();
    const stateLabel = unit.banished ? ` · 消失${unit.banish_turns_remaining > 0 ? `(${unit.banish_turns_remaining})` : ""}` : "";
    btn.innerHTML = `
      <div class="chip-main">${unit.name}</div>
      <div class="chip-sub">血 ${trimNumber(unit.hp)} · 魔 ${trimNumber(unit.mana)} · 攻 ${trimNumber(unit.stats.attack)} / 守 ${trimNumber(unit.stats.defense)}${stateLabel}</div>
    `;
    btn.addEventListener("click", () => {
      if (!canInteract()) return;
      // Switching between rider and mount should not open a drawer over the
      // movement controls. An already open dossier follows the switch.
      inspectBoardUnit(unit, { adoptIfControllable: true,
        openInfo: !state.rightRailCollapsed && state.battleDockTab === "info" });
      clearActionSelection();
      render();
    });
    strip.append(btn);
  });
}

export function renderChainPanel() {
  const panel = $("chain-panel");
  const caption = $("chain-caption");
  const skipBtn = $("skip-chain");
  const bar = $("battle-chain-bar");
  const text = $("battle-chain-text");
  if (panel) panel.innerHTML = "";
  const hideBar = () => {
    bar?.classList.add("hidden");
    if (text) text.textContent = "";
  };
  if (isGameOver()) {
    if (caption) caption.textContent = "对局已结束,无法再进行连锁。";
    skipBtn?.classList.add("hidden");
    hideBar();
    return;
  }
  if (isRespawnMode()) {
    const prompt = currentRespawnPrompt();
    const unit = unitById(prompt?.unit_id || "");
    if (caption) caption.textContent = prompt?.kind === "hell_rebirth"
      ? `${unit?.name || "该武将"} 正等待选择返场落点。`
      : `${unit?.name || "消失单位"} 正等待重新出现。`;
    skipBtn?.classList.add("hidden");
    hideBar();
    return;
  }
  if (isDamageChoiceMode()) {
    const prompt = state.battle.pending_damage_choice;
    if (caption) caption.textContent = promptAllocation(prompt)
      ? allocationHint(promptAllocation(prompt))
      : isBoardChoice(prompt)
      ? `${prompt.action_name} · ${boardChoiceHint(prompt)}`
      : prompt.kind === "probability_reroll"
      ? `${prompt.action_name} 的概率结果是 ${prompt.choice_context?.outcome ?? "?"}。绝境赌徒可接受或重判。`
      : prompt.kind === "hell_dragon_first"
      ? "古龙阵亡：选择第一名己方地狱单位，或放弃献祭。"
      : prompt.kind === "gentleman_guard"
      ? `矮小绅士可取消【${prompt.action_name}】的 ${prompt.damage} 点伤害；本体与分身共享两次额度。`
      : prompt.kind === "hell_dragon_second"
      ? "古龙阵亡：选择第二名不同的己方地狱单位，或放弃献祭。"
      : prompt.kind === "hell_dragon_effect"
      ? "两名献祭者中只可选择一名发动本次技能死亡后的特殊效果。"
      : prompt.kind === "hell_sacrifice"
      ? "赤候可以技能破坏一名己方地狱单位，或放弃这次牺牲。"
      : prompt.kind === "hell_death_strike"
      ? "刺客临死可选周围一名单位连续反击两次，或放弃。"
      : prompt.kind === "hell_rescue"
      ? "猎人临死可在原格救回一名已破坏的地狱友军，或放弃；猎人仍将延迟回场。"
      : prompt.kind === "attack_swap"
      ? "亚历山大的普攻已完成，请选择一名有合法落点的友军交换位置。"
      : prompt.kind === "optional_heal_target"
        ? `${prompt.action_name}：选择一名己方单位回复 ${prompt.damage} 点生命，或放弃。`
      : prompt.kind === "optional_unit_selection"
        ? `${prompt.action_name}：逐名选择合法单位，或点击“完成选择”。`
      : prompt.kind === "required_unit_selection"
        ? `${prompt.action_name}：先选择一名合法单位。`
      : prompt.kind === "optional_swap"
        ? "斯巴达克斯受到技能影响；可选一名友军换位，或保持位置。"
      : prompt.kind === "required_direction"
        ? `${prompt.action_name}：选择一个方向。`
      : prompt.kind === "required_option_selection"
        ? `${prompt.action_name}：选择一项效果。`
      : prompt.kind === "optional_skill_use"
        ? `${prompt.action_name}：现在可使用，或留待之后的敌方轮末。`
      : prompt.kind === "rotation"
        ? `安德鲁因【${prompt.action_name}】实际损失 ${prompt.damage} 点生命。选择友军战斗轮转，或保持位置。`
        : `拉奥将受到 ${prompt.damage} 点【${prompt.action_name}】伤害，请选择能力抵消或承受伤害。`;
    skipBtn?.classList.add("hidden");
    hideBar();
    return;
  }
  if (!isChainMode()) {
    if (caption) caption.textContent = "选择一个行动。连锁出现时，可选响应也会列在这里。";
    skipBtn?.classList.add("hidden");
    hideBar();
    return;
  }

  const chain = state.battle.pending_chain;
  const sourceUnit = unitById(chain.queued_action.actor_id);
  const currentReactor = unitById(chain.current_unit_id);
  const sourceSummary = chainQueuedActionPrompt(chain);
  const summary = `等待 ${currentReactor?.name || "响应方"} · ${sourceUnit?.name || "来源"} 的 ${sourceSummary}`;
  if (caption) caption.textContent = summary;
  if (text) text.textContent = summary;
  bar?.classList.remove("hidden");
  skipBtn?.classList.toggle("hidden", !visibleChain() || !viewerMustCommand(currentReactor));
}

export function renderLogs() {
  renderActionRecap();
  const logs = $("logs");
  if (!logs) return;
  const lines = (state.battle?.logs || []).slice().reverse();
  const signature = lines.join("\n");
  if (logs.dataset.viewKey === signature) return;
  const top = logs.scrollTop;
  const height = logs.scrollHeight;
  const atTop = top <= 4;
  logs.dataset.viewKey = signature;
  logs.replaceChildren();
  lines.forEach((line) => {
    const item = document.createElement("div");
    item.className = "log";
    item.textContent = line;
    logs.append(item);
  });
  if (!atTop) {
    logs.scrollTop = top + Math.max(0, logs.scrollHeight - height);
  }
}

function formatPostgameValue(value) {
  const number = Number(value || 0);
  if (!Number.isFinite(number)) return "0";
  return Number.isInteger(number) ? String(number) : String(Math.round(number * 1000) / 1000);
}

export function renderPostgameSummary() {
  const panel = $("postgame-summary");
  const summary = state.room?.postgame || {available: false};
  if (!panel) return;
  panel.classList.toggle("hidden", !summary.available);
  if (!summary.available) return;
  const winnerLabel = state.room?.mode === "bp"
    ? battleWinnerLabel(state.battle, state.room)
    : summary.winner_team_name;
  $("postgame-reason").textContent = `${winnerLabel}获胜：${summary.reason_text}`;
  const finalRound = battleRoundProgress(summary);
  if (finalRound) $("postgame-meta").dataset.roundLimit = String(finalRound.limit);
  else delete $("postgame-meta").dataset.roundLimit;
  $("postgame-meta").textContent = [finalRound?.label, `${Number(summary.completed_turns || 0)} 个武将回合`,
    `${Number(summary.duration_seconds || 0)} 秒`].filter(Boolean).join(" · ");
  $("postgame-formula").textContent = `综合贡献：${summary.mvp_formula}`;

  const teamStats = $("postgame-team-stats");
  teamStats.innerHTML = "";
  (summary.team_stats || []).forEach((team) => {
    const card = document.createElement("article");
    card.className = `postgame-team-card ${Number(team.team_id) === Number(summary.winner_team_id) ? "is-winner" : ""}`;
    const title = document.createElement("strong");
    const sideName = state.room?.mode === "bp" ? bpSidePlayerName(team.team_id, state.room) : "";
    title.textContent = `${sideName || team.team_name}${Number(team.team_id) === Number(summary.winner_team_id) ? " · 胜方" : ""}`;
    const line = document.createElement("span");
    line.textContent = `伤害 ${formatPostgameValue(team.damage_dealt)} · 治疗 ${formatPostgameValue(team.healing_done)} · 承伤 ${formatPostgameValue(team.damage_taken)} · 击破 ${team.kills || 0} · 破盾 ${team.shields_broken || 0} · 连锁 ${team.chain_reactions || 0}`;
    card.append(title, line);
    teamStats.append(card);
  });

  const mvpPanel = $("postgame-mvp");
  mvpPanel.innerHTML = "";
  if (summary.mvp) {
    const title = document.createElement("strong");
    title.textContent = `本局 MVP · ${summary.mvp.name}（综合贡献 ${formatPostgameValue(summary.mvp.contribution_score)}）`;
    const detail = document.createElement("span");
    detail.textContent = summary.mvp.explanation || "按本局实际贡献计算。";
    mvpPanel.append(title, detail);
  } else {
    mvpPanel.textContent = "本局没有足够数据生成 MVP。";
  }

  const fillPostgameRows = (body, rows, emptyLabel) => {
    if (!body) return;
    body.innerHTML = "";
    (rows || []).forEach((item) => {
      const row = document.createElement("tr");
      [
        `${item.name}${item.owner_name ? ` · ${item.owner_name}` : ""}`,
        formatPostgameValue(item.damage_dealt),
        formatPostgameValue(item.healing_done),
        formatPostgameValue(item.damage_taken),
        String(item.kills || 0),
        String(item.shields_broken || 0),
        String(item.chain_reactions || 0),
      ].forEach((value) => {
        const cell = document.createElement("td");
        cell.textContent = value;
        row.append(cell);
      });
      body.append(row);
    });
    if (!(rows || []).length && emptyLabel) {
      const row = document.createElement("tr");
      const cell = document.createElement("td");
      cell.colSpan = 7;
      cell.textContent = emptyLabel;
      row.append(cell);
      body.append(row);
    }
  };
  fillPostgameRows($("postgame-hero-stats"), summary.hero_stats || [], "本局没有单独的武将统计。");
  const soldierRows = summary.soldier_stats || [];
  fillPostgameRows($("postgame-soldier-stats"), soldierRows, "");
  $("postgame-soldier-section")?.classList.toggle("hidden", !soldierRows.length);

  const keyTurns = $("postgame-key-turns");
  keyTurns.innerHTML = "";
  (summary.key_turns || []).forEach((item) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "postgame-key-turn";
    const title = document.createElement("strong");
    title.textContent = `第 ${item.turn_index} 个武将回合 · ${item.title}`;
    const detail = document.createElement("span");
    detail.textContent = `${item.detail}${item.replay_step_index != null ? ` · 回放步骤 ${item.replay_step_index}` : ""}`;
    button.append(title, detail);
    button.disabled = item.replay_step_index == null || !state.room?.replay?.available;
    button.addEventListener("click", () => loadReplayStep(Number(item.replay_step_index)));
    keyTurns.append(button);
  });
  if (!(summary.key_turns || []).length) {
    const empty = document.createElement("span");
    empty.textContent = "本局没有可标记的关键回合。";
    keyTurns.append(empty);
  }
}

function bpSidePlayerName(teamId, room) {
  const source = state.holdBattleView && state.settlementSeats?.length ? state.settlementSeats : (room?.seats || []);
  const seats = source.filter((seat) => Number(seat.team_id) === Number(teamId) && (seat.occupied || seat.name));
  if (room?.bp?.individual && seats.length > 1) {
    return `${battleTeamLabel(teamId)}（${seats.map(seat => seat.name || `席位 ${seat.player_id}`).join("、")}）`;
  }
  const humans = seats.filter((seat) => !seat.is_ai && seat.name);
  if (humans.length) return humans.map((seat) => seat.name).join("、");
  return seats.find((seat) => seat.name)?.name || "";
}

export function battleWinnerLabel(battle, room) {
  const winner = Number(battle?.winner || 0);
  if (room?.mode === "bp") {
    const name = bpSidePlayerName(winner, room);
    if (name) return name;
  }
  const source = state.holdBattleView && state.settlementSeats?.length ? state.settlementSeats : (room?.seats || []);
  const seats = source.filter((seat) => Number(seat.team_id) === winner && (seat.occupied || seat.name));
  if (seats.length === 1) return seats[0].name || (seats[0].is_ai ? `AI ${seats[0].player_id}` : seats[0].team_name || "获胜方");
  return seats[0]?.team_name || (winner ? battleTeamLabel(winner) : "获胜方");
}

export function renderGameOverOverlay() {
  const overlay = $("game-over-overlay");
  const title = $("game-over-title");
  const rematch = $("game-over-rematch");
  const strategy = $("game-over-strategy");
  const back = $("game-over-back");
  const launch = currentBattleLaunch();
  if (!state.battle || !isGameOver() || state.screen !== "battle" || isReplayMode() || state.gameOverDismissed
      || tutorialState()?.lesson_id || state.room?.practice) {
    overlay.classList.add("hidden");
    if (!state.gameOverDismissed) state.gameOverShowDetails = false;
    return;
  }
  renderPostgameSummary();
  if (title) title.textContent = `${battleWinnerLabel(state.battle, state.room)} 获胜`;
  const showDetails = Boolean(state.gameOverShowDetails);
  $("game-over-overview")?.classList.toggle("hidden", showDetails);
  $("game-over-details")?.classList.toggle("hidden", !showDetails);
  const detailsToggle = $("game-over-details-toggle");
  if (detailsToggle) {
    detailsToggle.textContent = showDetails ? "返回总览" : "战斗详情";
    detailsToggle.classList.toggle("hidden", !state.room?.postgame?.available);
  }
  const tutorial = tutorialState();
  if (strategy) {
    const showStrategy = launch.source === "campaign" || Boolean(state.strategyCampaign);
    strategy.classList.toggle("hidden", !showStrategy);
    strategy.disabled = !showStrategy;
    strategy.classList.toggle("primary", showStrategy);
    strategy.classList.toggle("ghost", !showStrategy);
  }
  if (back) {
    back.classList.toggle("hidden", launch.source === "campaign");
    back.textContent = "退出战斗";
  }
  if (rematch) {
    const tutorial = tutorialState();
    rematch.classList.toggle("hidden", !tutorial);
    if (tutorial) {
      rematch.disabled = state.battle.winner !== 1 && !tutorial.can_retry_checkpoint;
      rematch.textContent = state.battle.winner === 1 ? "再次开始教学" : "从检查点重试";
    }
  }
  overlay.classList.remove("hidden");
}

export function renderRoomActionButtons() {
  const surrenderBtn = $("surrender-battle");
  if (!surrenderBtn) return;
  const canSurrender = Boolean(
    hasBattle()
      && !isGameOver()
      && !isReplayMode()
      && viewerPlayerId() !== null
      && state.room?.can_surrender !== false
      && state.screen === "battle",
  );
  surrenderBtn.classList.toggle("hidden", !canSurrender);
  surrenderBtn.disabled = !canSurrender || Boolean(state.connectionLostAt || state.battleSubmitting);
  if (canSurrender) {
    const canvas = $("board-stage")?.closest?.(".battle-canvas");
    const settings = $("toggle-battle-speed")?.parentElement;
    if (canvas && settings) {
      const area = canvas.getBoundingClientRect();
      const grid = $("board").getBoundingClientRect();
      // Never put the destructive control on top of a playable corner.
      const crowded = grid.left < area.left + 78 && grid.bottom > area.bottom - (area.width < 760 ? 110 : 68);
      const mount = crowded ? settings : canvas;
      if (surrenderBtn.parentElement !== mount) mount.append(surrenderBtn);
    }
  }
}

export function renderTargetCancelButton() {
  const btn = $("cancel-targeting");
  const visible = hasCancelableTargetSelection();
  btn.classList.toggle("hidden", !visible);
  btn.disabled = !visible;
}

export function renderTargetCompleteButton() {
  const btn = $("complete-targeting");
  if (!btn) return;
  const action = selectedAction();
  if (movePathSelection(action)) {
    btn.textContent = "确认移动";
  } else if (action && isChainMode()) {
    btn.textContent = "确认响应";
  } else {
    btn.textContent = "完成选择";
  }
  const visible = canCompleteTargetSelection();
  btn.classList.toggle("hidden", !visible);
  btn.disabled = !visible;
}
