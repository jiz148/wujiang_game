// Battle screen rendering: board, units, action panel and log.
import { $ } from '../core/dom.js';
import { battleSeatLabel, battleTeamLabel, roomTeamIds } from './teams.js';
import { boardChoice, boardChoiceHint, isBoardChoice } from './board-choices.js';
import { allocationHint, promptAllocation, showAllocation } from './stat-allocation.js';
import { setStagedPatternChoice } from './targeting.js';
import { attackCostText, describeAttack, paintAttackPreview, placeAttackPreview } from './attack-preview.js';
import { cellDirectionOptions, directionOnlySelection, skillPaymentOnly, skillPaymentOptions, skillPaymentPending, stagedCellDirectionCode, stagedDirectionOnly, stagedSkillPaymentCode } from '../tactical/targeting.js';
import { applyBoardCamera, boardBasePixels, clampBoardZoom } from '../core/events.js';
import { activeBundles, activeOccupantAt, allUnits, backstepFollowUpTargetIds, boardPieceZIndex, boardUnits, bundleFor, canInteract, currentRespawnPrompt, hasBattle, hasRoom, hoveredUnit, inspectBoardUnit, inspectedUnit, isAiTakeover, isChainMode, isDamageChoiceMode, isGameOver, isReplayMode, isRespawnMode, selectedUnit, stagedBackstepRetreatCell, stagedTarget, unitById, unitFootprintBounds, unitHasLargeFootprint, unitOccupiedCells, unitsAtCell, viewerPlayerId, viewerTeamId, visibleUnitAt } from '../core/net.js';
import { render } from '../core/render.js';
import { applyScreen } from '../core/router.js';
import { state, ui } from '../core/state.js';
import { effectiveProfileName } from '../platform/auth.js';
import { currentBattleLaunch, isCampaignBattleLaunch } from '../bridge/battle-launch.js';
import { isRandomRoomMode, loadReplayStep, onActionClick, performAction, roomModeMeta, setArmyOrder, shouldShowLobbyPanel } from '../tactical/room-api.js';
import { clearActionSelection } from '../tactical/session.js';
import { actionLabel, actionLimitLabel, actionManaLabel, actionNeedsTarget, actionTierLabel, actionTimingLabel, actionTitle, bodyDirectionSelection, canCompleteTargetSelection, cellDirectionSelection, choicePatternSelection, crowFormationSelection, currentPreview, fieldEffectMarker, fieldEffectsByCell, hasCancelableTargetSelection, movePathSelection, multiUnitSelection, unitPathSelection, normalizedPatternCells, optionSelection, patternSelection, patternSelectionCanComplete, randomRoomFallbackSummary, randomRoomRosterSize, reviveUnitCellSelection, stagedAttackVariantCode, stagedBodyCells, stagedBodyDirection, stagedCellDirection, stagedCellDirectionCell, stagedCrowFormationRavenIds, stagedCrowFormationTargetId, stagedMovePath, stagedMultiDirection, stagedMultiTargetIds, stagedOptionCode, stagedOptionTargetId, stagedPatternCells, stagedPatternChoiceCode, stagedReviveCell, stagedReviveUnitId, stagedStatCells, stagedStatName, stagedUnitCellsPlacements, stagedUnitCellsTargetId, stagedUnitDirection, stagedUnitDirectionTargetId, stagedUnitPath, stagedUnitPathTargetId, statCellRequired, statCellSelection, unitCellsSelection, unitDirectionSelection, unitIsSelectableTarget } from '../tactical/targeting.js';
import { skillPathSelection, stagedSkillPath } from '../tactical/targeting.js';
import { actionByCode, actionWheelLayer, displayActions, fieldEffectDuration, fieldEffects, flushPendingArmyVfx, hoveredAction, hpRatio, manaDisplayClass, manaPipsMarkup, positionKey, positionsToSet, renderBattleVfx, selectedAction, statusEffectLabel, trimNumber, tutorialState, unitBoundsRelativeToStage, unitStatusSummary } from '../tactical/vfx.js';

export function renderScreens() {
  applyScreen();
}

function hideBoardHint() {
  const node = $("board-alert");
  if (!node) return;
  node.className = "board-alert board-hint hidden";
  node.innerHTML = "";
}

function showBoardHint(title, body, actionsHtml = "") {
  const node = $("board-alert");
  if (!node) return;
  node.className = "board-alert board-hint is-active";
  node.innerHTML = `
    <button type="button" class="board-hint__icon" aria-label="${title}">!</button>
    <div class="board-hint__pop" role="tooltip">
      <strong>${title}</strong>
      <span>${body}</span>
    </div>
    ${actionsHtml ? `<div class="board-hint__actions board-alert-actions">${actionsHtml}</div>` : ""}
  `;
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
  help.textContent = tied.length ? "该格可供多个单位使用，请选择单位。" : boardChoiceHint(prompt);
  node.append(heading, help);
  const addChoice = (name, value) => {
    const button = document.createElement("button");
    button.className = "board-alert-choice";
    button.type = "button";
    button.textContent = name;
    button.addEventListener("click", () => {
      if (state.battle?.pending_damage_choice !== prompt) return;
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
    if (canInteract()) showPlacementHint(prompt, placement);
    else hideBoardHint();
    return;
  }
  const action = selectedAction();
  const paymentOptions = skillPaymentOptions(action);
  const paymentCode = stagedSkillPaymentCode(action);
  const paymentButtons = paymentOptions?.length > 1 ? paymentOptions.map((entry) => {
    const selected = entry.code === paymentCode;
    return `<button type="button" class="board-alert-choice ${selected ? "is-selected" : ""}"
      data-skill-payment="${escapeStatusMarkup(entry.code)}" aria-pressed="${selected}">${escapeStatusMarkup(entry.label || entry.code)}</button>`;
  }).join("") : "";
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
      <label class="board-alert-choice"><input type="checkbox" data-unit-skill-unit="${escape(target.unit_id)}">
      ${escape(target.name)} · <select data-unit-skill-code="${escape(target.unit_id)}">${(target.skills || []).map((skill) =>
        `<option value="${escape(skill.code)}">${escape(skill.name)}</option>`).join("")}</select></label>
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
      `<button type="button" class="board-alert-choice" data-mimic-source="${escape(source.unit_id)}" data-mimic-code="${escape(skill.code)}" ${skill.action.available ? "" : "disabled"} title="${escape(skill.action.reason || "")}">${escape(source.name)} · ${escape(skill.name)}（${["agency_borrowed_skill", "joe_touchdown", "divine_grace", "mirror_reaction", "xiaoyue_release"].includes(action.code) ? "" : "1点 + "}${trimNumber(skill.action.mana_cost)}魔）</button>`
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
      <label>技能 <select data-agency-skill>${options(source.skills.map((skill) => [skill.code, skill.name]), state.stagedPayload?.agencySkill || source.skills[0]?.code)}</select></label>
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
      <label>封印技能 <select data-heaven-skill>${target.skills.map((entry) => option(entry.code, entry.name, selectedSkill?.code)).join("")}</select></label>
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
    showBoardHint(prompt?.kind === "hell_rebirth" ? "地狱再临" : "重新出现",
      prompt?.kind === "hell_rebirth"
        ? `${unit?.name || "该武将"} 将以0魔回场。请点击蓝色高亮的合法相邻格。`
        : `${unit?.name || "该单位"} 即将重新出现。请点击蓝色高亮的最近可用格子。`);
    return;
  }

  if (action && movePathSelection(action)) {
    const chosenCells = stagedMovePath(action);
    showBoardHint(
      actionTitle(action),
      `${chosenCells.length ? `已选择 ${chosenCells.length} 格移动路径。` : "请逐格点出这次移动的路径。"} 绿色高亮表示单位最后会占据的格子；多格单位可以点击绿色占据区域来选择落点。可以提前点击“完成选择”，也可以点击已选格子回退路径。`,
    );
    return;
  }
  if (action && skillPathSelection(action)) {
    const cells = stagedSkillPath(action);
    showBoardHint(actionTitle(action),
      `逐格选择不重叠的攻击路径：已选 ${cells.length}/${skillPathSelection(action).max_steps} 格。点击已选格可回退；选满后点击“完成选择”。`);
    return;
  }
  if (action && unitPathSelection(action)) {
    const chosenId = stagedUnitPathTargetId(action);
    const path = stagedUnitPath(action);
    const selection = unitPathSelection(action);
    const buttons = (selection.candidates || []).map((entry) => `
      <button type="button" class="board-alert-choice ${chosenId === String(entry.id) ? "is-selected" : ""}" data-unit-path-target="${entry.id}">${entry.name}</button>
    `).join("");
    showBoardHint(actionTitle(action), chosenId
      ? `已选择${selection.subject_label || "目标"}；逐格点出 ${selection.max_steps} 步路径（当前 ${path.length} 步）。`
      : (selection.instruction || "先选择目标单位，再逐格指定路径。"), buttons);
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

  if (action?.code === "backstep_shot" && isChainMode()) {
    const retreatCell = stagedBackstepRetreatCell(action);
    const source = unitById(state.battle?.pending_chain?.queued_action?.actor_id || "");
    const targetIds = retreatCell ? backstepFollowUpTargetIds(action, retreatCell) : [];
    const canCounter = targetIds.some((id) => unitIsSelectableTarget(unitById(id)));
    if (!retreatCell) {
      showBoardHint(actionTitle(action), `先点击一个直线 2 格的撤步落点。撤步完成后，你可以选择只反击 ${source?.name || "原连锁来源"}，也可以直接点“完成选择”放弃反击。`);
      return;
    }
    showBoardHint(
      actionTitle(action),
      `${canCounter ? `撤步落点已确定。现在先决定是否反击：点击 ${source?.name || "原连锁来源"} 就会立刻反击；点击“完成选择”则表示不反击。` : "撤步落点已确定，但撤步后已无法攻击原连锁来源。请直接点“完成选择”结算。"} 再点一次已选落点可回到第一步。`,
    );
    return;
  }

  if (action && multiUnitSelection(action)) {
    const chosenIds = stagedMultiTargetIds(action);
    const direction = stagedMultiDirection(action);
    const buttons = (multiUnitSelection(action).directions || []).map((entry) => {
      const selected = direction && direction.dx === Number(entry.dx) && direction.dy === Number(entry.dy);
      return `<button type="button" class="board-alert-choice ${selected ? "is-selected" : ""}" data-multi-direction-dx="${entry.dx}" data-multi-direction-dy="${entry.dy}">${entry.label || `${entry.dx},${entry.dy}`}</button>`;
    }).join("");
    showBoardHint(
      actionTitle(action),
      multiUnitSelection(action).prompt
        || `${chosenIds.length ? `已选择 ${chosenIds.length} 个目标。` : "请点击高亮单位来选择目标。"} 选好后可以点击“完成选择”，再次点击同一目标可取消。`,
      buttons,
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
    const chosen = stagedOptionCode(action);
    const target = stagedOptionTargetId(action);
    const allowed = selection.options_by_target?.[target];
    const buttons = (selection.options || []).map((entry) => {
      const code = String(entry.code || "");
      const disabled = target && Array.isArray(allowed) && !allowed.includes(code);
      return `<button type="button" class="board-alert-choice ${chosen === code ? "is-selected" : ""}"
        data-option-code="${escapeStatusMarkup(code)}" ${disabled ? "disabled" : ""}>${escapeStatusMarkup(String(entry.label || code))}</button>`;
    }).join("");
    showBoardHint(actionTitle(action), selection.prompt || "选择效果后点击完成选择。", buttons);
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

  if (action && bodyDirectionSelection(action)) {
    const chosenCells = stagedBodyCells(action);
    const direction = stagedBodyDirection(action);
    const directionButtons = (bodyDirectionSelection(action).directions || []).map((entry) => {
      const selected = direction && Number(entry.dx) === direction.dx && Number(entry.dy) === direction.dy;
      return `<button type="button" class="board-alert-choice ${selected ? "is-selected" : ""}" data-direction-dx="${entry.dx}" data-direction-dy="${entry.dy}">${entry.label}</button>`;
    }).join("");
    showBoardHint(actionTitle(action), `点击岩神身体格选择要发射的部分，然后选择方向。当前已选 ${chosenCells.length} 格；再次点击已选身体格可取消。`, directionButtons);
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
        $("board-alert")?.querySelector("[data-edit-allocation]")?.addEventListener("click", () => {
          setStagedPatternChoice("");
          state.stagedPayload = { ...state.stagedPayload, allocationDraft: choiceCode.split(",").map(Number) };
          render();
        });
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
      showBoardHint(actionTitle(action), choicePatternSelection(action).choice_prompt || "先选择这次的 n，再逐格点击要覆盖的区域。", choiceButtons);
      return;
    }
    if (!chosenCells.length) {
      showBoardHint(actionTitle(action), `已选择 ${choiceLabel}。${choicePatternSelection(action).cell_prompt || "现在请逐格点击对应的合法区域；若已选满，可以直接点“完成选择”。"}`, choiceButtons);
      return;
    }
    showBoardHint(
      actionTitle(action),
      `已选择 ${choiceLabel}，并选中 ${chosenCells.length} 格。${canComplete ? "当前已经可以点击“完成选择”结算；若还想扩大到同一合法区域，可继续点蓝色高亮格子。" : "请继续点击蓝色高亮的剩余格子。"} 点击已选格子可撤回该格。`,
      choiceButtons,
    );
    return;
  }

  if (action && unitDirectionSelection(action)) {
    const targetId = stagedUnitDirectionTargetId(action);
    const direction = stagedUnitDirection(action);
    const buttons = (unitDirectionSelection(action).directions || []).map((entry) => {
      const selected = direction && direction.dx === Number(entry.dx) && direction.dy === Number(entry.dy);
      return `<button type="button" class="board-alert-choice ${selected ? "is-selected" : ""}" data-unit-direction-dx="${entry.dx}" data-unit-direction-dy="${entry.dy}">${entry.label || `${entry.dx},${entry.dy}`}</button>`;
    }).join("");
    showBoardHint(actionTitle(action), targetId ? "已选目标。请选择推动方向，再点“完成选择”。" : "请先点击要推动的近战目标，再选方向。", buttons);
    return;
  }

  if (action && directionOnlySelection(action)) {
    const direction = stagedDirectionOnly(action);
    const buttons = (directionOnlySelection(action).directions || []).map((entry) => {
      const selected = direction && direction.dx === Number(entry.dx) && direction.dy === Number(entry.dy);
      return `<button type="button" class="board-alert-choice ${selected ? "is-selected" : ""}" data-direction-only-dx="${entry.dx}" data-direction-only-dy="${entry.dy}">${entry.label || `${entry.dx},${entry.dy}`}</button>`;
    }).join("");
    showBoardHint(actionTitle(action), directionOnlySelection(action).prompt || "选择方向，再点“完成选择”。", buttons);
    return;
  }

  if (action && cellDirectionSelection(action)) {
    const cell = stagedCellDirectionCell(action);
    const direction = stagedCellDirection(action);
    const directionCode = stagedCellDirectionCode(action);
    const buttons = cellDirectionOptions(action, cell).map((entry) => {
      if (entry.code) {
        if (!cell) return "";
        const selected = entry.code === directionCode;
        return `<button type="button" class="board-alert-choice ${selected ? "is-selected" : ""}"
          data-cell-direction-code="${escapeStatusMarkup(entry.code)}" aria-pressed="${selected}">${escapeStatusMarkup(entry.label || entry.code)}</button>`;
      }
      const selected = direction && direction.dx === Number(entry.dx) && direction.dy === Number(entry.dy);
      return `<button type="button" class="board-alert-choice ${selected ? "is-selected" : ""}" data-cell-direction-dx="${entry.dx}" data-cell-direction-dy="${entry.dy}">${entry.label || `${entry.dx},${entry.dy}`}</button>`;
    }).join("");
    let hint = cell ? "已选落点。请选择攻击方向，再点“完成选择”。" : "请先点击直线位移的合法落点，再选攻击方向。";
    if (cellDirectionOptions(action, cell).some((entry) => entry.code)) {
      hint = cell ? (directionCode ? "已选落点和方向。点击“完成选择”施放。" : "已选落点。请选择攻击方向。")
        : (cellDirectionSelection(action).prompt || "请先点击合法落点，再选攻击方向。");
    }
    showBoardHint(actionTitle(action), hint, `${paymentButtons}${buttons}`);
    return;
  }

  if (action && patternSelection(action)) {
    const chosenCells = stagedPatternCells(action);
    const canComplete = patternSelectionCanComplete(action, chosenCells);
    if (!chosenCells.length) {
      showBoardHint(actionTitle(action), "请依次点击要覆盖的格子；若贴着边界导致剩余格子本应落在棋盘外，可以直接点“完成选择”，也可以随时取消。", paymentButtons);
      return;
    }
    showBoardHint(
      actionTitle(action),
      `已选 ${chosenCells.length} 格。${canComplete ? "当前已经可以点击“完成选择”结算；若还想扩大到同一合法区域，可继续点蓝色高亮格子。" : "请继续点击蓝色高亮的剩余格子。"} 点击已选格子可撤回该格。`,
      paymentButtons,
    );
    return;
  }

  if (action && actionNeedsTarget(action)) {
    showBoardHint(actionTitle(action), "请点击棋盘上蓝色高亮的可选目标或范围。");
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
      ui.armyMarchTimer = window.setTimeout(step, 110);
    } else {
      ui.armyMarchTimer = 0;
      flushPendingArmyVfx();
    }
  };
  ui.armyMarchTimer = window.setTimeout(step, 110);
}

function sideTone(playerId) {
  const viewer = viewerTeamId();
  if (viewer == null && state.room?.team_ids?.length) return "is-neutral";
  if (viewer == null) return Number(playerId) === 1 ? "is-friendly" : "is-hostile";
  return Number(playerId) === Number(viewer) ? "is-friendly" : "is-hostile";
}

export function renderBoard() {
  const board = $("board");
  const piecesLayer = $("board-pieces");
  const focused = document.activeElement;
  const restoreCell = focused?.matches?.(".cell:focus-visible") && board.contains(focused)
    && selectedAction()?.kind === "attack" ? focused.dataset : null;
  board.innerHTML = "";
  if (piecesLayer) piecesLayer.innerHTML = "";
  const preview = currentPreview();
  const selected = inspectedUnit();

  if (!state.battle) {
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
  const activeAction = hoveredAction();
  const bodySelectionActive = Boolean(preview.placement || bodyDirectionSelection(activeAction));
  const routeSteps = new Map(preview.placement?.path.map((pos, index) => [positionKey(pos), index + 1]));
  const aiPreviewCells = Array.isArray(state.aiPreview?.cells)
    ? state.aiPreview.cells.slice(0, Math.max(0, Number(state.aiPreview.visibleCount || 0)))
    : [];
  const aiPreviewKeys = positionsToSet(aiPreviewCells);
  const aiCurrentKey = aiPreviewCells.length ? positionKey(aiPreviewCells[aiPreviewCells.length - 1]) : "";
  const placementSize = Number(selectedAction()?.preview?.placement_size || 1);
  const shipFootprint = selectedAction()?.preview?.ship_footprint;
  const placementWidth = Number(shipFootprint?.width || placementSize);
  const placementHeight = Number(shipFootprint?.height || placementSize);
  const boardWidth = state.battle.board.width;
  const cellAt = [];

  for (let y = 0; y < state.battle.board.height; y += 1) {
    for (let x = 0; x < state.battle.board.width; x += 1) {
      const cell = document.createElement("button");
      cell.className = "cell";
      cell.type = "button";
      cell.dataset.x = x;
      cell.dataset.y = y;
      cell.style.gridColumn = String(x + 1);
      cell.style.gridRow = String(y + 1);
      cell.disabled = false;

      const unitsHere = boardUnits().filter(
        (unit) => unit.position && unitOccupiedCells(unit).some((cellPosition) => cellPosition.x === x && cellPosition.y === y),
      );
      const occupant = activeOccupantAt(x, y) || unitsHere.find((unit) => !unit.banished) || unitsHere[0] || null;
      const ghostUnits = unitsHere.filter((unit) => unit.banished);

      const key = `${x},${y}`;
      const terrain = Array.isArray(state.battle?.board?.terrain) ? state.battle.board.terrain : [];
      const isWall = terrain.some((item) => Number(item.x) === x && Number(item.y) === y && item.kind === "wall");
      const isBigRock = terrain.some((item) => Number(item.x) === x && Number(item.y) === y && item.kind === "big_rock");
      const cellEffects = fieldCellMap.get(key) || [];
      if (isWall) cell.classList.add("is-terrain-wall");
      if (isBigRock) cell.classList.add("is-terrain-big-rock");
      if (preview.cellKeys.has(key)) cell.classList.add("is-preview");
      if (preview.secondaryCellKeys.has(key)) cell.classList.add("is-secondary");
      if (preview.destinationCellKeys?.has(key)) cell.classList.add("is-footprint-destination");
      if (occupant && preview.targetIds.has(occupant.id)) cell.classList.add("is-target");
      if (unitOccupiedCells(selected).some((cellPosition) => cellPosition.x === x && cellPosition.y === y)) cell.classList.add("is-selected");
      if (unitOccupiedCells(chainSource).some((cellPosition) => cellPosition.x === x && cellPosition.y === y)) cell.classList.add("is-chain-source");
      if (unitOccupiedCells(chainReactor).some((cellPosition) => cellPosition.x === x && cellPosition.y === y)) cell.classList.add("is-chain-reactor");
      if (aiPreviewKeys.has(key)) cell.classList.add("is-ai-preview");
      if (aiCurrentKey && aiCurrentKey === key) cell.classList.add("is-ai-current");
      if (cellEffects.length) cell.classList.add("has-field-effect");
      const cellLabels = [`第 ${y + 1} 行，第 ${x + 1} 列`];
      if (occupant) {
        const label = state.room ? battleSeatLabel(occupant.player_id, occupant) : `队伍 ${occupant.player_id}`;
        cellLabels.push(`${occupant.name}，${label}`);
      } else cellLabels.push("空格");
      if (preview.cellKeys.has(key)) cellLabels.push("可选范围");
      if (preview.placement) {
        const entries = preview.placement.cells.get(key);
        if (entries) {
          cell.classList.add("is-placement-option");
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
      if (occupant && preview.targetIds.has(occupant.id)) cellLabels.push("可选目标");
      if (unitOccupiedCells(selected).some((cellPosition) => cellPosition.x === x && cellPosition.y === y)) cellLabels.push("当前选择");
      if (cellEffects.length) cellLabels.push(`战场状态：${cellEffects.map((effect) => effect.name).join("、")}`);
      if (isBigRock) cellLabels.push("大石头地形");
      cell.setAttribute?.("aria-label", cellLabels.join("；"));
      if (typeof cell.setAttribute !== "function") cell.ariaLabel = cellLabels.join("；");

      if (cellEffects.length) {
        const markerStack = document.createElement("div");
        markerStack.className = "cell-effects";
        cellEffects.forEach((effect) => {
          const marker = document.createElement("span");
          marker.className = "cell-effect-tag";
          marker.textContent = fieldEffectMarker(effect);
          marker.title = effect.description ? `${effect.name}:${effect.description}` : effect.name;
          markerStack.append(marker);
        });
        cell.append(markerStack);
      }

      if (ghostUnits.length) {
        cell.classList.add("has-ghost");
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

      cellAt[y * boardWidth + x] = cell;
      board.append(cell);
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
  boardUnits()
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
      const riddenMount = Boolean(unit.ridden_by_unit_id || unit.ridden_by_unit_ids?.length);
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
      const standingOnTerrain = !largeFootprint && unitsAtCell(placeX, placeY).some(
        (other) => other.id !== unit.id && other.standable_terrain,
      );
      const piece = document.createElement("div");
      piece.className = [
        "piece",
        "board-piece",
        `player-${unit.player_id}`,
        sideTone(unit.player_id),
        largeFootprint ? "is-footprint" : "",
        mountedRider ? "is-mounted-rider" : "",
        standingOnTerrain ? "is-terrain-occupant" : "",
        isStealthed ? "is-stealthed" : "",
        kind ? "is-soldier" : "is-hero",
        kind === "arrow_tower" ? "is-structure is-arrow-tower" : "",
        kind === "cannon" ? "is-siege-engine is-cannon" : "",
        kind === "cannon" && siegeReloadState(unit) === "ready" ? "is-loaded" : "",
      ].filter(Boolean).join(" ");
      piece.dataset.unitId = unit.id;
      if (state.room?.team_ids?.length) {
        piece.classList.add(`team-${unit.player_id}`);
        if (state.room.seat_count > 2 || unit.player_id > 2) {
          piece.dataset.teamMark = battleTeamLabel(unit.player_id)[0];
        }
      }
      if (mountedRider || standingOnTerrain) {
        piece.title = `${mountedRider ? "骑手：" : ""}${unit.name}（点击选择）`;
        piece.setAttribute?.("role", "button");
        piece.setAttribute?.("aria-label", `选择${mountedRider ? "骑手 " : ""}${unit.name}`);
        piece.tabIndex = 0;
        piece.addEventListener("pointerenter", (event) => {
          state.hoveredUnitId = unit.id;
          state.hoverPointer = { x: event.clientX, y: event.clientY };
          renderHoverCard();
        });
        piece.addEventListener("pointerleave", () => {
          state.hoveredUnitId = "";
          state.hoverPointer = null;
          renderHoverCard();
        });
      }
      piece.dataset.footprintWidth = String(bounds.width);
      piece.dataset.footprintHeight = String(bounds.height);
      if (unit.position || marchCell) {
        piece.dataset.x = String(placeX);
        piece.dataset.y = String(placeY);
      }
      piece.style.zIndex = String(boardPieceZIndex(unit));
      piece.style.setProperty("--hp-angle", `${hpRatio(unit) * 360}deg`);
      const hideMana = Boolean(kind);
      const face = pieceCoreMarkup(unit);
      piece.innerHTML = `
        ${footprintCellsMarkup}
        <div class="piece-ring ${isStealthed ? "is-stealthed" : ""}">
          ${kind ? `<div class="piece-core">${face}</div>` : face}
        </div>
        ${hideMana ? "" : `
        <div class="${manaDisplayClass(unit)}" aria-label="魔力 ${trimNumber(unit.mana)} / ${unit.unbounded_mana ? "无上限" : trimNumber(unit.max_mana || unit.base_stats?.mana || unit.stats?.max_mana || unit.stats?.mana || unit.mana)} ">
          ${manaPipsMarkup(unit)}
        </div>`}
      `;
      const host = !largeFootprint && !mountedRider && !standingOnTerrain ? cellAt[placeY * boardWidth + placeX] : null;
      if (host) {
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
        // 骑手占上方，血量放在坐骑实际占用的最下排左侧，避开骑手的名字。
        const corner = occupied.reduce((best, cell) =>
          cell.y > best.y || (cell.y === best.y && cell.x < best.x) ? cell : best, occupied[0] || unit.position);
        badge.style.gridColumn = `${placeX + 1 + (corner.x - bounds.minX)}`;
        badge.style.gridRow = `${placeY + 1 + (corner.y - bounds.minY)}`;
        badge.style.setProperty("--mount-health-ratio", `${percent}%`);
        (piecesLayer || board).append(badge);
      }
    });
  applyBoardCamera();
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
  const actions = displayActions();
  const signature = `${canInteract()}|${state.selectedActionCode || ""}|${state.effectSourceChoiceId || ""}|${actions.map((action) => `${action.code}|${action.available}|${action.description || ""}|${JSON.stringify(action.effect_source_options || [])}`).join("\n")}`;
  if (panel.dataset.viewKey === signature && panel.childElementCount) return;
  const scroll = panel.scrollTop;
  panel.dataset.viewKey = signature;
  panel.innerHTML = "";
  if (!actions.length) {
    const empty = document.createElement("div");
    empty.className = "queue-item";
    empty.textContent = isReplayMode() ? "回放中" : "暂无可用动作";
    panel.append(empty);
    return;
  }

  actions.forEach((action) => {
    const btn = document.createElement("button");
    const payer = action.mana_payer_unit_id && action.mana_payer_unit_id !== selectedUnit()?.id
      ? unitById(action.mana_payer_unit_id) : null;
    const manaLabel = `${actionManaLabel(action) || "不费魔"}${payer && action.mana_cost > 0 ? `（由${payer.name}支付）` : ""}`;
    const isSelected = state.selectedActionCode === action.code;
    const disabled = !canInteract() && action.kind !== "chain_skip";
    btn.className = `action-list-item ${isSelected ? "is-selected" : ""} ${disabled ? "is-disabled" : ""}`;
    btn.disabled = disabled;
    btn.innerHTML = `
      <div class="action-title">
        <span>${actionLabel(action)}</span>
        <span>${actionTimingLabel(action)}</span>
      </div>
      <div class="action-meta">${actionTierLabel(action)} · ${manaLabel} · ${actionLimitLabel(action)}</div>
      <div class="action-desc">${action.description || "无额外说明。"}</div>
    `;
    btn.addEventListener("pointerenter", (event) => {
      state.hoveredActionCode = action.code;
      state.hoverPointer = { x: event.clientX, y: event.clientY };
      renderHoverCard();
    });
    btn.addEventListener("pointermove", (event) => {
      state.hoveredActionCode = action.code;
      state.hoverPointer = { x: event.clientX, y: event.clientY };
      renderHoverCard();
    });
    btn.addEventListener("pointerleave", () => {
      state.hoveredActionCode = "";
      renderHoverCard();
    });
    btn.addEventListener("click", () => {
      onActionClick(action);
    });
    panel.append(btn);
    for (const source of action.effect_source_options || []) {
      const sourceBtn = document.createElement("button");
      const sourceSelected = isSelected && state.effectSourceChoiceId === source.unit_id;
      sourceBtn.type = "button";
      sourceBtn.className = `action-list-item ${sourceSelected ? "is-selected" : ""} ${disabled ? "is-disabled" : ""}`;
      sourceBtn.disabled = disabled;
      sourceBtn.innerHTML = `<div class="action-title"><span>${actionLabel(action)} · ${source.name}来源</span><span>${actionTimingLabel(action)}</span></div><div class="action-meta">法师支付魔费和次数，使用法师位置与数值</div>`;
      sourceBtn.addEventListener("click", () => onActionClick(action, source.unit_id));
      panel.append(sourceBtn);
    }
  });
  panel.scrollTop = scroll;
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
  const target = !multi && candidates.find(unit => unit.id === state.hoveredUnitId &&
    (!cellKeys.size || unitOccupiedCells(unit).some(cell => cellKeys.has(positionKey(cell)))));
  return { legal, affected: target ? `当前指向 · ${target.name}` : "尚未选定", target };
}

let forecastHoverId = "";

export function renderActionForecast() {
  forecastHoverId = state.hoveredUnitId;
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
  paintAttackPreview(info, target);
  const mana = attack ? attackCostText(attack, actor) : actionManaLabel(action) || "不消耗魔力";
  let effect = action.description || "按行动说明结算";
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
  const finalPosition = action.kind === "move"
    ? (destination ? `(${destination.x + 1}, ${destination.y + 1})` : "选择路径后显示")
    : (Number.isFinite(position?.x) && Number.isFinite(position?.y)
      ? `保持在 (${position.x + 1}, ${position.y + 1})` : "不改变站位");
  panel.innerHTML = `
    <strong>${actionLabel(action)}</strong>
    <div class="action-forecast-row"><span>资源消耗</span><span>${mana} · ${actionLimitLabel(action)}</span></div>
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

function renderActionWheel() {
  const layer = actionWheelLayer();
  if (!layer) return;
  layer.innerHTML = "";
  const unit = selectedUnit();
  const actions = displayActions();
  if (!unit || !actions.length || !viewerMustCommand(unit)) return;
  const promptedId = isDamageChoiceMode()
    ? state.battle.pending_damage_choice?.unit_id
    : isRespawnMode()
      ? currentRespawnPrompt()?.unit_id
      : isChainMode()
        ? state.battle.pending_chain?.current_unit_id
        : "";
  if (promptedId && unit.id !== promptedId) return;
  const action = selectedAction();
  if (action && actionNeedsTarget(action)) return;
  const stageRect = $("board-stage")?.getBoundingClientRect?.();
  const bounds = unitBoundsRelativeToStage(unit);
  if (!stageRect || !bounds) return;

  const buttonWidth = document.body.classList.contains("battle-mode") ? 74 : 84;
  const buttonHeight = document.body.classList.contains("battle-mode") ? 40 : 46;
  const gap = 10;
  const actionCount = actions.length;
  const columns = actionCount <= 3 ? 1 : actionCount <= 8 ? 2 : 3;
  const rows = Math.ceil(actionCount / columns);
  const clusterWidth = columns * buttonWidth + Math.max(0, columns - 1) * gap;
  const clusterHeight = rows * buttonHeight + Math.max(0, rows - 1) * gap;
  const centerX = bounds.left + bounds.width / 2;
  const centerY = bounds.top + bounds.height / 2;
  const placements = [
    {
      left: bounds.right + 16,
      top: centerY - clusterHeight / 2,
      score: stageRect.width - bounds.right,
      required: clusterWidth + 16,
    },
    {
      left: bounds.left - 16 - clusterWidth,
      top: centerY - clusterHeight / 2,
      score: bounds.left,
      required: clusterWidth + 16,
    },
    {
      left: centerX - clusterWidth / 2,
      top: bounds.bottom + 16,
      score: stageRect.height - bounds.bottom,
      required: clusterHeight + 16,
    },
    {
      left: centerX - clusterWidth / 2,
      top: bounds.top - 16 - clusterHeight,
      score: bounds.top,
      required: clusterHeight + 16,
    },
  ];
  if (bounds.right < 0 || bounds.bottom < 0 || bounds.left > stageRect.width || bounds.top > stageRect.height) {
    return;
  }
  const chosen = placements.find((placement) => placement.score >= placement.required)
    || placements.sort((a, b) => b.score - a.score)[0];
  const anchorLeft = chosen.left;
  const anchorTop = chosen.top;
  if (
    anchorLeft + clusterWidth < 0
    || anchorTop + clusterHeight < 0
    || anchorLeft > stageRect.width
    || anchorTop > stageRect.height
  ) {
    return;
  }

  actions.forEach((action, index) => {
    const btn = document.createElement("button");
    const isSelected = state.selectedActionCode === action.code;
    const disabled = !canInteract() && action.kind !== "chain_skip";
    const column = index % columns;
    const row = Math.floor(index / columns);
    btn.className = `action-btn ${isSelected ? "is-selected" : ""}`;
    if (disabled) btn.classList.add("is-disabled");
    btn.disabled = disabled;
    btn.style.left = `${anchorLeft + column * (buttonWidth + gap)}px`;
    btn.style.top = `${anchorTop + row * (buttonHeight + gap)}px`;
    btn.innerHTML = `${actionLabel(action)}<small>${actionTimingLabel(action)}</small>`;
    btn.addEventListener("pointerenter", (event) => {
      state.hoveredActionCode = action.code;
      state.hoverPointer = { x: event.clientX, y: event.clientY };
      renderHoverCard();
    });
    btn.addEventListener("pointermove", (event) => {
      state.hoveredActionCode = action.code;
      state.hoverPointer = { x: event.clientX, y: event.clientY };
      renderHoverCard();
    });
    btn.addEventListener("pointerleave", () => {
      state.hoveredActionCode = "";
      renderHoverCard();
    });
    btn.addEventListener("click", () => {
      onActionClick(action);
    });
    layer.append(btn);
  });
}

export function renderBoardOverlays() {
  renderBattleVfx();
  renderBoardAlert();
  renderActionWheel();
  placeAttackPreview();
}

export function scheduleBoardOverlayRender() {
  if (ui.boardOverlayRenderHandle && typeof window.cancelAnimationFrame === "function") {
    window.cancelAnimationFrame(ui.boardOverlayRenderHandle);
  }
  if (typeof window.requestAnimationFrame === "function") {
    ui.boardOverlayRenderHandle = window.requestAnimationFrame(() => {
      ui.boardOverlayRenderHandle = 0;
      renderBoardOverlays();
    });
    return;
  }
  renderBoardOverlays();
}

function escapeStatusMarkup(value) {
  return value.replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}

function traitDisplayName(trait) {
  const count = Number(trait.revivals);
  const remaining = Number(trait.revivals_remaining);
  if (Number.isInteger(count) && count >= 0 && Number.isInteger(remaining) && remaining >= 0) {
    return `${trait.name}（复活 ${count}/${count + remaining}）`;
  }
  return trait.name;
}

function renderUnitHoverCard(unit) {
  const statuses = escapeStatusMarkup(unitStatusSummary(unit).join(" · ") || "无");
  const traits = escapeStatusMarkup((unit.traits || []).map(traitDisplayName).join(" · ") || "无");
  const cellHealth = (unit.body_cell_health || []).map((cell) =>
    `(${cell.x},${cell.y}) ${trimNumber(cell.hp)}/${trimNumber(cell.max_hp)}`).join(" · ");
  return `
    <strong>${unit.name}</strong>
    <p>${unit.role} · ${unit.attribute} / ${unit.race} · ${battleSeatLabel(unit.player_id, unit)}</p>
    <p>血 ${trimNumber(unit.hp)} / ${trimNumber(unit.max_hp)} · 魔 ${trimNumber(unit.mana)} / ${unit.unbounded_mana ? "∞" : trimNumber(unit.max_mana || unit.base_stats?.mana || unit.stats?.max_mana || unit.stats?.mana || unit.mana)} · 魔力点 ${trimNumber(unit.mana_points || unit.stats?.mana_points || 0)}</p>
    ${cellHealth ? `<p>逐格生命：${cellHealth}</p>` : ""}
    <p>盾 ${unit.total_shields} · 闪 ${unit.dodge_charges} · 攻 ${trimNumber(unit.stats.attack)} / 守 ${trimNumber(unit.stats.defense)}</p>
    <p>状态:${statuses}</p>
    <p>特性:${traits}</p>
  `;
}

function renderActionHoverCard(action) {
  return `
    <strong>${actionTitle(action)}</strong>
    <p>${action.description}</p>
    <p>${actionTierLabel(action)} · ${actionTimingLabel(action)} · ${actionManaLabel(action) || "不消耗魔力"}</p>
    <p>${actionLimitLabel(action)} · ${actionNeedsTarget(action) ? "需要选取目标" : "无需额外目标"}</p>
  `;
}

function chainQueuedActionSummary(chain) {
  return chain?.queued_action_effect_summary || chain?.queued_action?.description || "\u539f\u52a8\u4f5c\u5c06\u6309\u539f\u58f0\u660e\u7ee7\u7eed\u7ed3\u7b97\u3002";
}

export function chainQueuedActionPrompt(chain) {
  const summary = chainQueuedActionSummary(chain);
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
  if (!cell || !board?.contains(cell)) return;
  state.hoveredUnitId = visibleUnitAt(Number(cell.dataset.x), Number(cell.dataset.y))?.id || "";
}

export function renderHoverCard() {
  if (state.selectedActionCode && state.hoveredUnitId !== forecastHoverId) renderActionForecast();
  const card = $("hover-card");
  const unit = hoveredUnit();
  const action = !unit ? actionByCode(state.hoveredActionCode) : null;
  if ((!unit && !action) || !state.battle || state.screen !== "battle") {
    card.classList.add("is-empty");
    card.dataset.viewKey = "";
    card.innerHTML = "";
    return;
  }
  card.classList.remove("is-empty");
  const markup = unit ? renderUnitHoverCard(unit) : renderActionHoverCard(action);
  if (card.dataset.viewKey === markup) return;
  card.dataset.viewKey = markup;
  card.innerHTML = markup;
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
  if (!meta || !meta.actor_is_ai) {
    state.aiPreview = null;
    return;
  }
  const battleState = nextBattle || previousBattle || state.liveBattle || state.battle;
  const previewCells = actionPreviewCells(meta, battleState);
  state.aiPreview = {
    id: Number(meta?.id || 0),
    cells: previewCells,
    visibleCount: Math.max(0, Math.min(previewCells.length, Number(meta?.visible_count || 0))),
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
    lobbyBtn.textContent = campaignBattle ? "返回战役" : "房间大厅";
    lobbyBtn.classList.toggle("hidden", !hasRoom());
  }
  const takeoverPanel = $("ai-takeover-panel");
  const takeoverBtn = $("ai-takeover-toggle");
  if (takeoverPanel) {
    const tutorial = state.room?.experience_kind === "tutorial";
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

function resourceRatio(current, max) {
  const top = Number(max || 0);
  if (top <= 0) return 0;
  return Math.max(0, Math.min(1, Number(current || 0) / top));
}

function unitMaxMana(unit) {
  return Number(unit.max_mana || unit.base_stats?.mana || unit.stats?.max_mana || unit.stats?.mana || unit.mana || 0);
}

export function renderSelectedCard() {
  const panel = $("selected-card");
  const unit = inspectedUnit();
  if (!unit) {
    panel.className = "selected-card is-empty";
    panel.textContent = isGameOver()
      ? `${battleWinnerLabel(state.battle, state.room)} 已获胜。`
      : "";
    return;
  }
  const statusEntries = (unit.statuses || []).map(statusEffectLabel);
  if (unit.banished) {
    statusEntries.unshift(`消失${unit.banish_turns_remaining > 0 ? `(${unit.banish_turns_remaining})` : ""}`);
  }
  const statuses = escapeStatusMarkup(statusEntries.join(" · ") || "无");
  const traits = escapeStatusMarkup((unit.traits || []).map(traitDisplayName).join(" · ") || "无");
  const cellHealth = (unit.body_cell_health || []).map((cell) =>
    `(${cell.x},${cell.y}) ${trimNumber(cell.hp)}/${trimNumber(cell.max_hp)}`).join(" · ");
  const maxMana = unitMaxMana(unit);
  const hpPercent = Math.round(resourceRatio(unit.hp, unit.max_hp) * 100);
  const manaPercent = Math.round(resourceRatio(unit.mana, maxMana) * 100);
  const viewer = viewerTeamId();
  const sideLabel = viewer == null ? "" : (unit.player_id === viewer ? "己方 · " : "敌方 · ");
  panel.className = `${unit.id !== state.selectedUnitId ? "selected-card is-inspecting" : "selected-card"} ${sideTone(unit.player_id)}`;
  panel.dataset.unitId = unit.id;
  panel.innerHTML = `
    <div class="selected-card__head">
      <div class="selected-card__who">
        <strong>${unit.name}</strong>
        <span>${sideLabel}${battleSeatLabel(unit.player_id, unit)} · ${unit.role} / ${unit.attribute} / ${unit.race}</span>
      </div>
      <span class="hero-level-tag">Lv ${trimNumber(unit.level || 1)}</span>
    </div>
    <div class="selected-card__section">
      <div class="selected-card__meter">
        <span>血</span>
        <div class="selected-card__bar" aria-hidden="true"><i style="width: var(--hp-live, ${hpPercent}%)"></i></div>
        <b>${trimNumber(unit.hp)} / ${trimNumber(unit.max_hp)}</b>
      </div>
      <div class="selected-card__meter is-mana">
        <span>魔</span>
        <div class="selected-card__bar" aria-hidden="true"><i style="width: ${manaPercent}%"></i></div>
        <b>${trimNumber(unit.mana)} / ${unit.unbounded_mana ? "∞" : trimNumber(maxMana)}</b>
      </div>
      <div class="selected-card__vitals">
        固定护盾 ${unit.shields || 0} · 临时护盾 ${unit.temporary_shields || 0} · 闪避 ${unit.dodge_charges || 0}
      </div>
      ${cellHealth ? `<div class="selected-card__vitals">逐格生命：${cellHealth}</div>` : ""}
      <div class="selected-card__vitals"><strong>状态</strong> ${statuses}</div>
      ${unit.siege_reload_cycle ? `<div class="selected-card__vitals">装填：${siegeReloadLabel(siegeReloadState(unit), unit)}</div>` : ""}
    </div>
    <div class="selected-card__section">
      <div class="selected-card__stats">
        <span>攻 ${trimNumber(unit.stats.attack)}</span>
        <span>守 ${trimNumber(unit.stats.defense)}</span>
        <span>速 ${trimNumber(unit.stats.speed)}</span>
        <span>范 ${trimNumber(unit.stats.attack_range)}</span>
        <span>魔力点 ${trimNumber(unit.mana_points || unit.stats?.mana_points || 0)}</span>
      </div>
    </div>
    <div class="selected-card__section">
      <div class="statline"><strong>特性</strong> ${traits}</div>
      <div class="statline"><strong>原始技能</strong> ${unit.raw_skill_text || "无"}</div>
      <div class="statline"><strong>原始特性</strong> ${unit.raw_trait_text || "无"}</div>
      ${unit.weather_effect_text ? `<div class="statline"><strong>天气效果</strong> ${unit.weather_effect_text}</div>` : ""}
    </div>
  `;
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

function currentTurnPlayerId(battle) {
  const armyTurn = Boolean(battle?.is_army_turn || battle?.army?.is_army_turn);
  const unit = unitById(battle?.active_turn_unit_id);
  const raw = armyTurn
    ? (battle?.army?.army_turn_player_id ?? battle?.active_player)
    : (battle?.active_player ?? unit?.player_id);
  return Number(raw) || 1;
}

function currentTurnSubject(battle) {
  if (Boolean(battle?.is_army_turn || battle?.army?.is_army_turn)) {
    return "军队";
  }
  const handoff = unitById(battle?.control_handoff_unit_id);
  if (handoff) return `${handoff.name}（控制权交接）`;
  const unit = unitById(battle?.active_turn_unit_id);
  return unit?.name || battle?.active_turn_unit_name || "武将";
}

export function renderBattleTurnBanner() {
  const banner = $("battle-turn-banner");
  if (!banner) return;
  const battle = state.battle;
  const visible = hasBattle() && (!isGameOver() || isReplayMode());
  banner.classList.toggle("hidden", !visible);
  banner.replaceChildren();
  if (!visible) return;
  const playerId = currentTurnPlayerId(battle);
  const completed = Number(battle?.completed_turns || 0);
  const turnIndex = Math.max(1, Number(battle?.turn_number || completed + 1 || 1));
  const limit = Number(battle?.turn_timeout_limit || 0);
  const round = document.createElement("span");
  round.className = "battle-turn-banner__round";
  if (isGameOver()) {
    round.textContent = limit > 0 ? `终局 · 原第 ${turnIndex}/${limit} 回合` : `终局 · 原第 ${turnIndex} 回合`;
    banner.append(round);
    return;
  }
  round.textContent = limit > 0 ? `第 ${turnIndex}/${limit} 回合` : `第 ${turnIndex} 回合`;
  const tag = document.createElement("span");
  tag.className = `battle-turn-banner__player team-${playerId}`;
  const unit = unitById(battle.control_handoff_unit_id || battle.active_turn_unit_id);
  tag.textContent = battleSeatLabel(playerId, unit);
  const subject = document.createElement("span");
  subject.className = "battle-turn-banner__subject";
  subject.textContent = `的${currentTurnSubject(battle)}回合`;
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
  label?.classList.toggle("hidden", !bundles.length);
  bundles.forEach((entry) => {
    const unit = unitById(entry.unit_id);
    if (!unit) return;
    const btn = document.createElement("button");
    btn.className = `unit-chip ${state.selectedUnitId === unit.id ? "is-selected" : ""}`;
    btn.disabled = !canInteract();
    const stateLabel = unit.banished ? ` · 消失${unit.banish_turns_remaining > 0 ? `(${unit.banish_turns_remaining})` : ""}` : "";
    btn.innerHTML = `
      <div class="chip-main">${unit.name}</div>
      <div class="chip-sub">血 ${trimNumber(unit.hp)} · 魔 ${trimNumber(unit.mana)} · 攻 ${trimNumber(unit.stats.attack)} / 守 ${trimNumber(unit.stats.defense)}${stateLabel}</div>
    `;
    btn.addEventListener("click", () => {
      if (!canInteract()) return;
      inspectBoardUnit(unit, { adoptIfControllable: true });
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
      ? `${unit?.name || "地狱武将"} 正等待选择地狱再临落点。`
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
  skipBtn?.classList.remove("hidden");
}

export function renderLogs() {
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
  $("postgame-meta").textContent = `${Number(summary.completed_turns || 0)} 个武将回合 · ${Number(summary.duration_seconds || 0)} 秒`;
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
  if (!state.battle || !isGameOver() || state.screen !== "battle" || isReplayMode() || state.gameOverDismissed) {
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
}

export function renderTargetCancelButton() {
  const btn = $("cancel-targeting");
  const visible = hasCancelableTargetSelection();
  btn.classList.toggle("hidden", !visible);
  btn.classList.toggle("is-attention", visible);
  btn.disabled = !visible;
}

export function renderTargetCompleteButton() {
  const btn = $("complete-targeting");
  if (!btn) return;
  const action = selectedAction();
  if (action?.code === "backstep_shot" && isChainMode()) {
    const retreatCell = stagedBackstepRetreatCell(action);
    const targetIds = retreatCell ? backstepFollowUpTargetIds(action, retreatCell) : [];
    const canCounter = targetIds.some((id) => unitIsSelectableTarget(unitById(id)));
    btn.textContent = retreatCell ? (canCounter ? "不反击并完成" : "完成撤步") : "完成选择";
  } else {
    btn.textContent = "完成选择";
  }
  const visible = canCompleteTargetSelection();
  btn.classList.toggle("hidden", !visible);
  btn.classList.toggle("is-attention", visible);
  btn.disabled = !visible;
}
