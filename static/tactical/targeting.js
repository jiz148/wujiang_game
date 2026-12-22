// Target selection, range preview and action legality on the grid.
import { battleTeamLabel } from './teams.js';
import { boardChoice, isBoardChoice } from './board-choices.js';
import { allUnits, backstepFollowUpTargetIds, backstepSelectionCanComplete, canInteract, currentRespawnPrompt, isChainMode, isGameOver, isRespawnMode, selectedUnit, stagedBackstepRetreatCell, sharedBodyCell, stagedTarget, unitById, unitFootprintCellsAt, unitHasLargeFootprint, unitOccupiedCells, unitsAtCell, unitsCanOverlapOnBoard, viewerPlayerId, viewerTeamId } from '../core/net.js';
import { state } from '../core/state.js';
import { choiceHeading } from './compass.js';
import { rectangleOptions } from './range-shapes.js';
import { planMove } from './move-routes.js';
import { effectiveProfileName } from '../platform/auth.js';
import { fieldEffects, positionKey, positionsToSet, selectedAction, targetIdsToSet, trimNumber } from '../tactical/vfx.js';

function viewerOwnsUnit(unit) {
  return Boolean(unit) && viewerTeamId() !== null && unit.player_id === viewerTeamId();
}

function actingSideCanSeeUnit(unit) {
  const actor = selectedUnit();
  return Boolean(unit)
    && ((viewerOwnsUnit(unit)) || (viewerPlayerId() === null && actor && actor.player_id === unit.player_id));
}

export function unitIsSelectableTarget(unit) {
  return Boolean(unit)
    && !unit.banished
    && !unit.cannot_be_targeted
    && (!unit.statuses.some((status) => status.name === "隐身")
      || unit.stealth_revealed || actingSideCanSeeUnit(unit));
}

// A rider can cover a legal mount target. Keep explicit rider targets and
// only consider the seat on this cell, even on a multi-passenger ship.
export function skillTargetAtCell(action, targetIds, occupant, unitsHere) {
  if (action?.kind !== "skill" || !occupant || !targetIds.size || targetIds.has(occupant.id)) {
    return occupant;
  }
  return unitsHere.find(unit => targetIds.has(unit.id) && !unit.banished
    && (occupant.mounted_on_unit_id === unit.id || unit.mounted_on_unit_id === occupant.id)) || occupant;
}

function previewCellsForTargetIds(targetIds = []) {
  return targetIds
    .map((id) => unitById(id))
    .filter((unit) => unit?.position && !unit.banished)
    .flatMap((unit) => unitOccupiedCells(unit))
    .filter(Boolean);
}

function cellInBounds(cell) {
  return Boolean(state.battle)
    && cell.x >= 0
    && cell.y >= 0
    && cell.x < state.battle.board.width
    && cell.y < state.battle.board.height;
}

function unitIdsAtCells(cells = []) {
  const keys = positionsToSet(cells);
  return allUnits()
    .filter((unit) => unit.position && !unit.banished && unitOccupiedCells(unit).some((cell) => keys.has(positionKey(cell))))
    .map((unit) => unit.id);
}

export function sameCell(left, right) {
  return Boolean(left && right) && left.x === right.x && left.y === right.y;
}

export function skillPaymentOptions(action) {
  const options = action?.preview?.payment_options;
  return Array.isArray(options) ? options : null;
}

export function stagedSkillPaymentCode(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code) return "";
  const options = skillPaymentOptions(action);
  if (!options?.length) return "";
  if (options.length === 1) return options[0].code;
  const code = state.stagedPayload?.paymentCode;
  return options.some((entry) => entry.code === code) ? code : "";
}

export function skillPaymentPending(action) {
  return skillPaymentOptions(action) !== null && !stagedSkillPaymentCode(action);
}

export function skillPaymentOnly(action) {
  return skillPaymentOptions(action) !== null && !action.preview.requires_target;
}

export function setStagedSkillPaymentCode(code) {
  const action = selectedAction();
  if (!skillPaymentOptions(action)?.some((entry) => entry.code === code)) return;
  state.stagedPayload = { ...state.stagedPayload, paymentCode: code };
}

export function patternSelection(action) {
  const mode = action?.preview?.selection?.mode;
  return mode === "pattern_cells" || mode === "choice_pattern" ? action.preview.selection : null;
}

export function patternSelectionIsOrdered(action) {
  return Boolean(patternSelection(action)?.ordered);
}

export function choicePatternSelection(action) {
  return action?.preview?.selection?.mode === "choice_pattern" ? action.preview.selection : null;
}

export function attackChoicePatternSelection(action) {
  return action?.kind === "attack" ? choicePatternSelection(action) : null;
}

export function movePathSelection(action) {
  return action?.preview?.selection?.mode === "move_path" ? action.preview.selection : null;
}

export function unitPathSelection(action) {
  return action?.preview?.selection?.mode === "unit_path" ? action.preview.selection : null;
}

export function skillPathSelection(action) {
  return action?.preview?.selection?.mode === "skill_path" ? action.preview.selection : null;
}

export function stagedSkillPath(action = selectedAction()) {
  if (!skillPathSelection(action) || state.selectedActionCode !== action.code) return [];
  return normalizedMovePath(state.stagedPayload?.cells || []);
}

export function setStagedSkillPath(cells) {
  state.stagedPayload = { cells: normalizedMovePath(cells) };
}

export function stagedUnitPathTargetId(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !unitPathSelection(action)) return "";
  return String(state.stagedPayload?.unitPathTargetId || "");
}

export function stagedUnitPath(action = selectedAction()) {
  if (!unitPathSelection(action) || state.selectedActionCode !== action.code) return [];
  return normalizedMovePath(state.stagedPayload?.path || []);
}

export function setStagedUnitPathTargetId(id) {
  state.stagedPayload = id ? { unitPathTargetId: String(id), path: [] } : null;
}

export function setStagedUnitPath(path) {
  const id = stagedUnitPathTargetId();
  if (id) state.stagedPayload = { unitPathTargetId: id, path: normalizedMovePath(path) };
}

export function multiUnitSelection(action) {
  return action?.preview?.selection?.mode === "multi_unit" ? action.preview.selection : null;
}

export function unitCellsSelection(action) {
  return action?.preview?.selection?.mode === "unit_cells" ? action.preview.selection : null;
}

export function stagedUnitCellsPlacements(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !unitCellsSelection(action)) return [];
  return Array.isArray(state.stagedPayload?.placements) ? state.stagedPayload.placements : [];
}

export function stagedUnitCellsTargetId(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !unitCellsSelection(action)) return "";
  return String(state.stagedPayload?.unitCellsTargetId || "");
}

export function setStagedUnitCellsTargetId(id) {
  state.stagedPayload = { placements: stagedUnitCellsPlacements(), unitCellsTargetId: String(id || "") };
}

export function setStagedUnitCellsPlacements(placements) {
  state.stagedPayload = { placements, unitCellsTargetId: "" };
}

export function crowFormationSelection(action) {
  return action?.preview?.selection?.mode === "crow_formation" ? action.preview.selection : null;
}

export function stagedCrowFormationTargetId(action = selectedAction()) {
  if (!crowFormationSelection(action) || state.selectedActionCode !== action.code) return "";
  return String(state.stagedPayload?.crowTargetId || "");
}

export function stagedCrowFormationRavenIds(action = selectedAction()) {
  if (!crowFormationSelection(action) || state.selectedActionCode !== action.code) return [];
  return normalizedTargetIds(state.stagedPayload?.ravenIds || []);
}

export function setStagedCrowFormationTargetId(targetId) {
  const id = String(targetId || "");
  state.stagedPayload = id ? { crowTargetId: id, ravenIds: [] } : null;
}

export function setStagedCrowFormationRavenIds(ids) {
  const target = stagedCrowFormationTargetId();
  if (!target) return;
  state.stagedPayload = { crowTargetId: target, ravenIds: normalizedTargetIds(ids) };
}

export function unitDirectionSelection(action) {
  return action?.preview?.selection?.mode === "unit_direction" ? action.preview.selection : null;
}

export function cellDirectionSelection(action) {
  return action?.preview?.selection?.mode === "cell_direction" ? action.preview.selection : null;
}

export function cellDirectionOptions(action, cell) {
  const selection = cellDirectionSelection(action);
  const options = selection?.directions_by_cell && cell
    ? selection.directions_by_cell[positionKey(cell)] || [] : selection?.directions || [];
  if (!cell) return options;
  return options.filter(entry => directionArea(action, cell, entry)?.length !== 0);
}

// null means no footprint was supplied. Never guess an attack's area from
// its heading. An explicitly empty clipped area is outside the board.
export function directionArea(action, cell, entry) {
  if (!cell || !entry) return null;
  if (entry.code && action.preview?.direction_destinations) {
    return action.preview.direction_destinations.filter(item =>
      sameCell(item.landing, cell) && item.choice_code === entry.code).flatMap(item => item.destination_cells || []);
  }
  const skill = selectedUnit()?.skills?.find(item => item.code === action.code);
  const offsets = skill?.direction_offsets?.[entry.dx + "," + entry.dy];
  if (!offsets) return null;
  return offsets.map(offset => ({x: cell.x + offset.x, y: cell.y + offset.y})).filter(cellInBounds);
}

export function directionOnlySelection(action) {
  return action?.preview?.selection?.mode === "direction_only" ? action.preview.selection : null;
}

export function stagedDirectionOnly(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !directionOnlySelection(action)) return null;
  const direction = state.stagedPayload?.direction;
  return direction?.dx == null || direction?.dy == null ? null
    : { dx: Number(direction.dx), dy: Number(direction.dy) };
}

export function setStagedDirectionOnly(direction) {
  state.stagedPayload = { direction: { dx: Number(direction.dx), dy: Number(direction.dy) } };
}

export function stagedCellDirectionCell(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !cellDirectionSelection(action)) return null;
  const cell = state.stagedPayload?.cell;
  return cell?.x == null || cell?.y == null ? null : { x: Number(cell.x), y: Number(cell.y) };
}

export function stagedCellDirection(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !cellDirectionSelection(action)) return null;
  const direction = state.stagedPayload?.direction;
  return direction?.dx == null || direction?.dy == null ? null
    : { dx: Number(direction.dx), dy: Number(direction.dy) };
}

export function stagedCellDirectionCode(action = selectedAction()) {
  if (!stagedCellDirectionCell(action)) return "";
  return state.stagedPayload?.cellDirectionCode || "";
}

export function setStagedCellDirectionCell(cell) {
  const action = selectedAction();
  const sameLanding = sameCell(cell, stagedCellDirectionCell(action));
  const current = stagedCellDirection();
  const direction = current && cellDirectionOptions(action, cell).some(option =>
    Number(option.dx) === current.dx && Number(option.dy) === current.dy) ? current : null;
  const code = sameLanding ? stagedCellDirectionCode(action) : "";
  const paymentCode = stagedSkillPaymentCode(action);
  state.stagedPayload = { cell: { x: Number(cell.x), y: Number(cell.y) },
    ...(direction ? { direction } : {}), ...(code ? { cellDirectionCode: code } : {}),
    ...(paymentCode ? { paymentCode } : {}) };
}

export function setStagedCellDirection(direction) {
  const cell = stagedCellDirectionCell();
  if (!cell) return;
  state.stagedPayload = { ...state.stagedPayload,
    direction: { dx: Number(direction.dx), dy: Number(direction.dy) } };
}

export function setStagedCellDirectionCode(code) {
  const action = selectedAction();
  const cell = stagedCellDirectionCell(action);
  if (!cell || !cellDirectionOptions(action, cell).some((entry) => entry.code === code)) return;
  state.stagedPayload = { ...state.stagedPayload, cellDirectionCode: code };
}

export function stagedUnitDirectionTargetId(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !unitDirectionSelection(action)) return "";
  return String(state.stagedPayload?.targetUnitId || "");
}

export function setStagedUnitDirectionTargetId(targetId) {
  const direction = state.stagedPayload?.direction;
  state.stagedPayload = { targetUnitId: String(targetId || ""), ...(direction ? { direction } : {}) };
}

export function stagedUnitDirection(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !unitDirectionSelection(action)) return null;
  const direction = state.stagedPayload?.direction;
  return direction?.dx == null || direction?.dy == null ? null
    : { dx: Number(direction.dx), dy: Number(direction.dy) };
}

export function setStagedUnitDirection(direction) {
  const targetUnitId = stagedUnitDirectionTargetId();
  state.stagedPayload = { targetUnitId, direction: { dx: Number(direction.dx), dy: Number(direction.dy) } };
}

export function statCellSelection(action) {
  return action?.preview?.selection?.mode === "stat_cells" ? action.preview.selection : null;
}

export function optionSelection(action) {
  return action?.preview?.selection?.mode === "option" ? action.preview.selection : null;
}

export function usesTargetOptions(action) {
  const selection = optionSelection(action);
  return Boolean(selection?.requires_unit && selection.options_by_target && !selection.options?.length);
}

// Some skills supply full choices per unit. Others supply a shared list
// with only the allowed codes per unit (e.g. changing a unit's race).
export function optionEntries(action) {
  const selection = optionSelection(action);
  if (!selection) return [];
  const target = stagedOptionTargetId(action);
  const allowed = selection.options_by_target?.[target];
  if (usesTargetOptions(action)) return target && Array.isArray(allowed) ? allowed : [];
  const entries = selection.options || [];
  if (!target || !selection.options_by_target) return entries;
  return entries.map(entry => ({
    ...entry, disabled: entry.disabled || !allowed?.includes(entry.code),
  }));
}

export function stagedOptionCode(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !optionSelection(action)) return "";
  return String(state.stagedPayload?.optionCode || "");
}

export function stagedOptionTargetId(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !optionSelection(action)) return "";
  return String(state.stagedPayload?.targetUnitId || "");
}

export function setStagedOptionCode(code) {
  state.stagedPayload = { ...(state.stagedPayload || {}), optionCode: String(code || "") };
  delete state.stagedPayload.growthCell;
}

// The unit's anchor can be anywhere inside its current square. The new
// corner is the extreme point of the actual added cells in this direction.
export function growthPlan(action) {
  const selection = optionSelection(action);
  if (!selection?.cells_by_option || selection.requires_unit || !selection.options?.length) return null;
  const choices = [];
  const cells = new Map();
  const body = positionsToSet(unitOccupiedCells(selectedUnit()));
  for (const entry of selection.options) {
    const heading = choiceHeading(entry);
    const added = selection.cells_by_option[entry.code];
    if (!heading?.dx || !heading.dy || !added?.length) return null;
    const score = p => p.x * heading.dx + p.y * heading.dy;
    const corner = added.reduce((a, b) => score(a) > score(b) ? a : b);
    const choice = {code:entry.code, heading, added, corner};
    choices.push(choice);
    const inner = {x:corner.x - heading.dx, y:corner.y - heading.dy};
    const clickable = body.size > 1 && body.has(positionKey(inner)) ? [...added, inner] : added;
    for (const p of clickable) {
      const key = positionKey(p);
      const distance = Math.abs(p.x - corner.x) + Math.abs(p.y - corner.y);
      const previous = cells.get(key);
      if (!previous || distance < previous.distance) cells.set(key, {distance, choices:[choice]});
      else if (distance === previous.distance) previous.choices.push(choice);
    }
  }
  const tied = cells.get(state.stagedPayload?.growthCell)?.choices || [];
  return {cells, choices, tied};
}

export function selectGrowthCell(plan, key) {
  const choices = plan.cells.get(key)?.choices;
  if (!choices?.length) return false;
  if (choices.length === 1) setStagedOptionCode(choices[0].code);
  else state.stagedPayload = {...state.stagedPayload, optionCode:"", growthCell:key};
  return true;
}

export function setStagedOptionTargetId(id, action = selectedAction()) {
  const target = String(id || "");
  if (target === stagedOptionTargetId(action)) return;
  state.stagedPayload = { ...(state.stagedPayload || {}), targetUnitId: target };
  if (usesTargetOptions(action)) {
    const choices = optionEntries(action).filter(entry => !entry.disabled);
    setStagedOptionCode(choices.length === 1 ? choices[0].code : "");
  }
}

export function bodyDirectionSelection(action) {
  return action?.preview?.selection?.mode === "body_direction" ? action.preview.selection : null;
}

export function reviveUnitCellSelection(action) {
  // Legacy helper name retained for the repair UI; both modes share the
  // object-provided candidate and legal-cell selection contract.
  return ["revive_unit_cell", "unit_cell"].includes(action?.preview?.selection?.mode)
    ? action.preview.selection : null;
}

export const unitCellSelection = reviveUnitCellSelection;

export function normalizedPatternCells(cells = []) {
  const normalized = [];
  const seen = new Set();
  cells.forEach((cell) => {
    if (!cell || cell.x == null || cell.y == null) return;
    const next = { x: Number(cell.x), y: Number(cell.y) };
    const key = positionKey(next);
    if (seen.has(key)) return;
    seen.add(key);
    normalized.push(next);
  });
  return normalized;
}

export function selectionPatterns(action) {
  const selection = patternSelection(action);
  if (!selection) return [];
  if (Number(selection.required_cells || 0) > 0 && (!Array.isArray(selection.patterns) || !selection.patterns.length)) {
    return [];
  }
  const rawPatterns = choicePatternSelection(action)
    ? ((selection.choices || []).find((entry) => String(entry.code || "") === stagedPatternChoiceCode(action))?.patterns || [])
    : (Array.isArray(selection.patterns) ? selection.patterns : []);
  return rawPatterns
    .map((pattern) => normalizedPatternCells(pattern))
    .filter((pattern) => pattern.length);
}

export function stagedPatternCells(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !patternSelection(action)) return [];
  return normalizedPatternCells(Array.isArray(state.stagedPayload?.cells) ? state.stagedPayload.cells : []);
}

export function stagedPatternChoiceCode(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !choicePatternSelection(action)) return "";
  return String(state.stagedPayload?.choiceCode || "").trim();
}

function stagedPatternState({ choiceCode = "", cells = [], attackVariant = "", paymentCode = "" } = {}) {
  const nextChoice = String(choiceCode || "").trim();
  const nextCells = normalizedPatternCells(cells);
  const nextVariant = String(attackVariant || "").trim();
  if (!nextChoice && !nextCells.length && !nextVariant && !paymentCode) return null;
  return {
    ...(nextChoice ? { choiceCode: nextChoice } : {}),
    ...(nextCells.length ? { cells: nextCells } : {}),
    ...(nextVariant ? { attackVariant: nextVariant } : {}),
    ...(paymentCode ? { paymentCode } : {}),
  };
}

export function stagedAttackVariantCode(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || action.kind !== "attack") return "";
  return String(state.stagedPayload?.attackVariant || "").trim();
}

export function setStagedAttackVariant(variantCode) {
  const action = selectedAction();
  if (!action || action.kind !== "attack") return;
  const next = String(variantCode || "").trim();
  const valid = !next || (action.attackVariants || []).some((entry) => String(entry.code || "") === next);
  if (!valid) return;
  state.stagedPayload = stagedPatternState({
    choiceCode: stagedPatternChoiceCode(action),
    cells: stagedPatternCells(action),
    attackVariant: next,
  });
}

export function stagedAttackActionPayload(action = selectedAction()) {
  const payload = { ...(action?.attack_payload || {}) };
  const variant = (action?.attackVariants || []).find(
    (entry) => String(entry.code || "") === stagedAttackVariantCode(action),
  );
  if (variant?.attack_payload) Object.assign(payload, variant.attack_payload);
  const choiceCode = stagedPatternChoiceCode(action);
  if (choiceCode) payload.choice_code = choiceCode;
  return payload;
}

export function setStagedPatternChoice(choiceCode) {
  const action = selectedAction();
  if (!choicePatternSelection(action)) return;
  const next = String(choiceCode || "").trim();
  const keepCells = next && next === stagedPatternChoiceCode(action) ? stagedPatternCells(action) : [];
  state.stagedPayload = stagedPatternState({
    choiceCode: next,
    cells: keepCells,
    attackVariant: stagedAttackVariantCode(action),
    paymentCode: stagedSkillPaymentCode(action),
  });
}

export function setStagedPatternCells(cells) {
  const normalized = normalizedPatternCells(cells);
  const choiceCode = stagedPatternChoiceCode();
  const sealTarget = selectedAction()?.code === "heaven_punishment" ? {
    heavenTarget: state.stagedPayload?.heavenTarget,
    heavenSkill: state.stagedPayload?.heavenSkill,
  } : null;
  const next = stagedPatternState({
    choiceCode,
    cells: normalized,
    attackVariant: stagedAttackVariantCode(),
    paymentCode: stagedSkillPaymentCode(),
  });
  state.stagedPayload = sealTarget ? { ...sealTarget, ...(next || {}) } : next;
}

export function stagedMovePath(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !movePathSelection(action)) return [];
  return normalizedMovePath(Array.isArray(state.stagedPayload?.path) ? state.stagedPayload.path : []);
}

export function setStagedMovePath(path) {
  const normalized = normalizedMovePath(path);
  state.stagedPayload = normalized.length ? { path: normalized } : null;
}

function normalizedMovePath(path = []) {
  return path
    .filter((cell) => cell && cell.x != null && cell.y != null)
    .map((cell) => ({ x: Number(cell.x), y: Number(cell.y) }));
}

function normalizedTargetIds(ids = []) {
  const normalized = [];
  const seen = new Set();
  ids.forEach((id) => {
    const next = String(id || "").trim();
    if (!next || seen.has(next)) return;
    seen.add(next);
    normalized.push(next);
  });
  return normalized;
}

export function stagedMultiTargetIds(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !multiUnitSelection(action)) return [];
  const explicit = Array.isArray(state.stagedPayload?.targetUnitIds) ? state.stagedPayload.targetUnitIds : [];
  return normalizedTargetIds(explicit);
}

export function stagedMultiDirection(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !multiUnitSelection(action)) return null;
  const direction = state.stagedPayload?.direction;
  return direction?.dx == null || direction?.dy == null ? null
    : { dx: Number(direction.dx), dy: Number(direction.dy) };
}

export function setStagedMultiDirection(direction) {
  state.stagedPayload = { targetUnitIds: stagedMultiTargetIds(),
    direction: { dx: Number(direction.dx), dy: Number(direction.dy) } };
}

export function setStagedMultiTargetIds(ids) {
  const normalized = normalizedTargetIds(ids);
  const direction = stagedMultiDirection();
  state.stagedPayload = normalized.length || direction ? { targetUnitIds: normalized, direction } : null;
}

export function stagedStatName(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !statCellSelection(action)) return "";
  return String(state.stagedPayload?.statName || "").trim();
}

export function setStagedStatName(statName) {
  const cells = stagedStatCells();
  const next = String(statName || "").trim();
  state.stagedPayload = next || cells.length ? { statName: next, cells } : null;
}

export function stagedStatCells(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !statCellSelection(action)) return [];
  return normalizedPatternCells(Array.isArray(state.stagedPayload?.cells) ? state.stagedPayload.cells : []);
}

export function setStagedStatCells(cells) {
  const statName = stagedStatName();
  const normalized = normalizedPatternCells(cells);
  state.stagedPayload = statName || normalized.length ? { statName, cells: normalized } : null;
}

export function statCellRequired(action) {
  return Number(statCellSelection(action)?.required_cells || 0);
}

function statCellSelectionCanComplete(action, chosen = stagedStatCells(action)) {
  const selection = statCellSelection(action);
  if (!selection) return false;
  const statName = stagedStatName(action);
  const validStats = new Set((selection.stats || []).map((entry) => String(entry.code || "")));
  return Boolean(statName && validStats.has(statName) && chosen.length === statCellRequired(action));
}

export function stagedBodyCells(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !bodyDirectionSelection(action)) return [];
  return normalizedPatternCells(Array.isArray(state.stagedPayload?.cells) ? state.stagedPayload.cells : []);
}

export function setStagedBodyCells(cells) {
  const direction = stagedBodyDirection();
  const normalized = normalizedPatternCells(cells);
  state.stagedPayload = normalized.length || direction ? { cells: normalized, ...(direction ? { direction } : {}) } : null;
}

export function stagedBodyDirection(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !bodyDirectionSelection(action)) return null;
  const direction = state.stagedPayload?.direction;
  if (!direction || direction.dx == null || direction.dy == null) return null;
  return { dx: Number(direction.dx), dy: Number(direction.dy) };
}

export function setStagedBodyDirection(direction) {
  const cells = stagedBodyCells();
  const normalized = direction && direction.dx != null && direction.dy != null
    ? { dx: Number(direction.dx), dy: Number(direction.dy) }
    : null;
  state.stagedPayload = cells.length || normalized ? { cells, ...(normalized ? { direction: normalized } : {}) } : null;
}

function bodyDirectionSelectionCanComplete(action, chosen = stagedBodyCells(action)) {
  const direction = stagedBodyDirection(action);
  return Boolean(bodyDirectionSelection(action) && chosen.length && direction);
}

export function stagedReviveUnitId(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !reviveUnitCellSelection(action)) return "";
  return String(state.stagedPayload?.reviveUnitId || "").trim();
}

export function stagedReviveCell(action = selectedAction()) {
  if (!action || state.selectedActionCode !== action.code || !reviveUnitCellSelection(action)) return null;
  const cell = state.stagedPayload?.cell;
  if (!cell || cell.x == null || cell.y == null) return null;
  return { x: Number(cell.x), y: Number(cell.y) };
}

export function setStagedReviveUnitId(unitId) {
  const action = selectedAction();
  if (!reviveUnitCellSelection(action)) return;
  const next = String(unitId || "").trim();
  const current = next && next === stagedReviveUnitId(action) ? stagedReviveCell(action) : null;
  state.stagedPayload = next || current ? { ...(next ? { reviveUnitId: next } : {}), ...(current ? { cell: current } : {}) } : null;
}

export function setStagedReviveCell(cell) {
  const reviveUnitId = stagedReviveUnitId();
  const next = cell && cell.x != null && cell.y != null ? { x: Number(cell.x), y: Number(cell.y) } : null;
  state.stagedPayload = reviveUnitId || next ? { ...(reviveUnitId ? { reviveUnitId } : {}), ...(next ? { cell: next } : {}) } : null;
}

function reviveCandidate(action, unitId = stagedReviveUnitId(action)) {
  const id = String(unitId || "").trim();
  return (reviveUnitCellSelection(action)?.candidates || []).find((entry) => String(entry.id || "") === id) || null;
}

export function reviveSelectionCells(action) {
  const candidate = reviveCandidate(action);
  if (candidate) return candidate.cells || [];
  return action.preview?.cells || [];
}

function reviveUnitCellSelectionCanComplete(action) {
  const cell = stagedReviveCell(action);
  const unitId = stagedReviveUnitId(action);
  if (!reviveUnitCellSelection(action) || !unitId || !cell) return false;
  return positionsToSet(reviveSelectionCells(action)).has(positionKey(cell));
}

function movePathMaxSteps(action) {
  return Number(movePathSelection(action)?.max_steps || 0);
}

function movePathHead(action, chosen = stagedMovePath(action)) {
  if (chosen.length) return chosen[chosen.length - 1];
  return selectedUnit()?.position || null;
}

function cellBlockedForMover(unit, cell, action = null) {
  if (!unit) return true;
  const footprintCells = unitFootprintCellsAt(unit, cell);
  if (!footprintCells.every(cellInBounds)) return true;
  // Only ordinary move previews contain legal landing anchors. They include
  // both walking onto a mount and a mount picking up a passenger.
  if (movePathSelection(action)
      && action.preview.cells?.some((anchor) => sameCell(anchor, cell))) return false;
  const occupants = footprintCells.flatMap((footprintCell) => unitsAtCell(footprintCell.x, footprintCell.y))
    .filter((other, index, list) => other.id !== unit.id && list.findIndex((entry) => entry.id === other.id) === index);
  const blockingOccupants = occupants.filter((other) => !unitsCanOverlapOnBoard(unit, other));
  return blockingOccupants.length > 0;
}

// Only the point the player aims at changes. Each staged step stays in the
// engine's coordinates, including when the body has negative offsets or holes.
export function moveReference(unit) {
  const free = sharedBodyCell(unit);
  if (free) return {x: free.x - unit.position.x, y: free.y - unit.position.y};
  const cells = unitFootprintCellsAt(unit, {x: 0, y: 0});
  const xs = cells.map(p => p.x);
  const ys = cells.map(p => p.y);
  const x = (Math.min(...xs) + Math.max(...xs)) / 2;
  const y = (Math.min(...ys) + Math.max(...ys)) / 2;
  const distance = p => (p.x - x) ** 2 + (p.y - y) ** 2;
  // On an even body, tie-break towards the top left. Always use an occupied cell.
  return cells.sort((a, b) => distance(a) - distance(b) || a.y - b.y || a.x - b.x)[0];
}

function largeMovePlan(action, unit, chosen, search = false) {
  const origin = unit.position;
  const ref = moveReference(unit);
  const aim = anchor => ({x: anchor.x + ref.x, y: anchor.y + ref.y});
  const head = movePathHead(action, chosen);
  const max = movePathMaxSteps(action);
  const plan = planMove(action.preview, origin, chosen, aim, search);
  if (plan) return {unit, origin, head, chosen, aim, max, ...plan};
  // Reachable positions omit the start. An explicit route can return to it.
  const stops = positionsToSet(action.preview.cells || []);
  stops.add(positionKey(origin));
  const canStop = anchor => stops.has(positionKey(anchor));
  const terrain = positionsToSet(state.battle.board.terrain || []);
  const steps = [];
  if (chosen.length < max) {
    for (let dy = -1; dy <= 1; dy += 1) {
      for (let dx = -1; dx <= 1; dx += 1) {
        if (!dx && !dy) continue;
        const anchor = {x: head.x + dx, y: head.y + dy};
        const body = unitFootprintCellsAt(unit, anchor);
        if (!cellInBounds(anchor) || !body.every(cellInBounds)) continue;
        const landing = canStop(anchor);
        if (!landing) {
          // A pass-through step is only useful in the middle of a path. A
          // movement effect can restrict the final position alone.
          if (chosen.length + 1 >= max) continue;
          if (unit.can_cross_terrain === false && body.some(p => terrain.has(positionKey(p))
              || unitsAtCell(p.x, p.y).some(other => other.id !== unit.id && other.standable_terrain))) continue;
          if (!unit.ignore_units_while_moving && cellBlockedForMover(unit, anchor, action)) continue;
        }
        steps.push({anchor, point: aim(anchor), dx, dy, canStop: landing});
      }
    }
  }
  return {
    unit, origin, head, steps, chosen, aim, max,
    canStop: chosen.length > 0 && chosen.length <= max && canStop(head),
  };
}

export function movePathAnchorForClickedCell(action, clickedCell, chosen = stagedMovePath(action)) {
  if (!movePathSelection(action)) return null;
  const unit = selectedUnit();
  if (unit?.position && unitHasLargeFootprint(unit)) {
    return largeMovePlan(action, unit, chosen).steps.find(step => sameCell(step.point, clickedCell))?.anchor || null;
  }
  return nextMovePathCells(action, chosen).find(anchor => sameCell(anchor, clickedCell)) || null;
}

export function movePathIndexForClickedCell(action, clickedCell, chosen = stagedMovePath(action)) {
  // Multi-cell bodies have an explicit undo button. A cell under a body
  // must never silently rewind the path or pick a different direction.
  if (!movePathSelection(action) || unitHasLargeFootprint(selectedUnit())) return -1;
  for (let index = chosen.length - 1; index >= 0; index -= 1) {
    const anchor = chosen[index];
    if (sameCell(anchor, clickedCell)) return index;
  }
  return -1;
}

function nextMovePathCells(action, chosen = stagedMovePath(action)) {
  const unit = selectedUnit();
  const head = movePathHead(action, chosen);
  const maxSteps = movePathMaxSteps(action);
  if (!unit?.position || !head || !state.battle || chosen.length >= maxSteps) return [];
  const plan = planMove(action.preview, unit.position, chosen, undefined, false);
  if (plan) return plan.steps.map(step => step.anchor);
  const next = [];
  for (let dx = -1; dx <= 1; dx += 1) {
    for (let dy = -1; dy <= 1; dy += 1) {
      if (dx === 0 && dy === 0) continue;
      const candidate = { x: head.x + dx, y: head.y + dy };
      if (!cellInBounds(candidate)) continue;
      if (cellBlockedForMover(unit, candidate, action) && !unit.ignore_units_while_moving) continue;
      next.push(candidate);
    }
  }
  return next;
}

export function nextUnitPathCells(action, chosen = stagedUnitPath(action)) {
  const unit = unitById(stagedUnitPathTargetId(action));
  const head = chosen.length ? chosen[chosen.length - 1] : unit?.position;
  const selection = unitPathSelection(action);
  const limit = Number(selection?.max_steps || 0);
  if (!unit?.position || !head || chosen.length >= limit || !action.preview.target_unit_ids.includes(unit.id)) return [];
  const region = positionsToSet(selection.path_cells ?? action.preview.cells ?? []);
  const terrain = positionsToSet(state.battle.board.terrain || []);
  const blockedTerrain = p => unit.can_cross_terrain === false && (terrain.has(positionKey(p))
    || unitsAtCell(p.x, p.y).some(other => other.id !== unit.id && other.standable_terrain));
  if (unitFootprintCellsAt(unit, head).some(blockedTerrain)) return [];
  const next = [];
  for (let dx = -1; dx <= 1; dx += 1) {
    for (let dy = -1; dy <= 1; dy += 1) {
      if (!dx && !dy) continue;
      const candidate = { x: head.x + dx, y: head.y + dy };
      if (!unitFootprintCellsAt(unit, candidate).every(cell =>
          cellInBounds(cell) && region.has(positionKey(cell)) && !blockedTerrain(cell))) continue;
      if ((!unit.ignore_units_while_moving || chosen.length + 1 === limit) && cellBlockedForMover(unit, candidate)) continue;
      next.push(candidate);
    }
  }
  return next;
}

export function nextSkillPathCells(action, chosen = stagedSkillPath(action)) {
  const unit = selectedUnit();
  const limit = Number(skillPathSelection(action)?.max_steps || 0);
  if (!unit?.position || !state.battle || chosen.length >= limit) return [];
  const body = unitOccupiedCells(unit);
  const heads = chosen.length ? [chosen[chosen.length - 1]] : body;
  const used = positionsToSet([...body, ...chosen]);
  const allowed = positionsToSet(action.preview?.cells || []);
  const next = [];
  for (const head of heads) {
    for (let dx = -1; dx <= 1; dx += 1) {
      for (let dy = -1; dy <= 1; dy += 1) {
        if (!dx && !dy) continue;
        const cell = { x: head.x + dx, y: head.y + dy };
        const key = positionKey(cell);
        if (cellInBounds(cell) && allowed.has(key) && !used.has(key)
          && !next.some((other) => sameCell(other, cell))) next.push(cell);
      }
    }
  }
  return next;
}

function movePathCanComplete(action, chosen = stagedMovePath(action)) {
  const unit = selectedUnit();
  const plan = planMove(action.preview, unit?.position, chosen, undefined, false);
  if (plan) return plan.canStop;
  if (unit?.position && unitHasLargeFootprint(unit)) {
    return largeMovePlan(action, unit, chosen).canStop;
  }
  return Boolean(movePathSelection(action) && chosen.length && unit
    && !cellBlockedForMover(unit, chosen[chosen.length - 1], action));
}

function multiUnitSelectionCanComplete(action, chosen = stagedMultiTargetIds(action)) {
  const selection = multiUnitSelection(action);
  if (!selection) return false;
  if (isChainMode() && chosen.some(id => !action.preview.target_unit_ids?.includes(id))) return false;
  const minTargets = Number(selection.min_targets || 1);
  const maxTargets = Number(selection.max_targets || chosen.length || minTargets);
  const directions = selection.directions || [];
  const direction = stagedMultiDirection(action);
  return chosen.length >= minTargets && chosen.length <= maxTargets
    && (!directions.length || (direction && directions.some((item) =>
      Number(item.dx) === direction.dx && Number(item.dy) === direction.dy)));
}

function cellsMatchExactly(left = [], right = []) {
  if (left.length !== right.length) return false;
  const rightKeys = positionsToSet(right);
  return left.every((cell) => rightKeys.has(positionKey(cell)));
}

function matchingSelectionPatterns(action, chosen = stagedPatternCells(action)) {
  const patterns = selectionPatterns(action);
  if (!chosen.length) return patterns;
  if (patternSelectionIsOrdered(action)) {
    return patterns.filter((pattern) => chosen.length <= pattern.length
      && chosen.every((cell, index) => sameCell(cell, pattern[index])));
  }
  return patterns.filter((pattern) => {
    const patternKeys = positionsToSet(pattern);
    return chosen.every((cell) => patternKeys.has(positionKey(cell)));
  });
}

export function nextPatternSelectionCells(action, chosen = stagedPatternCells(action)) {
  const selection = patternSelection(action);
  const required = Number(selection?.required_cells || 0);
  if (required > 0 && (!Array.isArray(selection?.patterns) || !selection.patterns.length)) {
    if (chosen.length >= required) return [];
    const chosenKeys = positionsToSet(chosen);
    return (action.preview?.cells || []).filter((cell) => !chosenKeys.has(positionKey(cell)));
  }
  if (patternSelectionIsOrdered(action)) {
    const next = [];
    const seen = new Set();
    matchingSelectionPatterns(action, chosen).forEach((pattern) => {
      const cell = pattern[chosen.length];
      if (!cell) return;
      const key = positionKey(cell);
      if (seen.has(key)) return;
      seen.add(key);
      next.push(cell);
    });
    return next;
  }
  const chosenKeys = positionsToSet(chosen);
  const next = [];
  const seen = new Set();
  matchingSelectionPatterns(action, chosen).forEach((pattern) => {
    pattern.forEach((cell) => {
      const key = positionKey(cell);
      if (chosenKeys.has(key) || seen.has(key)) return;
      seen.add(key);
      next.push(cell);
    });
  });
  return next;
}

export function patternSelectionCanComplete(action, chosen = stagedPatternCells(action)) {
  if (!chosen.length) return false;
  const selection = patternSelection(action);
  const required = Number(selection?.required_cells || 0);
  if (required > 0 && (!Array.isArray(selection?.patterns) || !selection.patterns.length)) {
    const legalKeys = positionsToSet(action.preview?.cells || []);
    return chosen.length === required && chosen.every((cell) => legalKeys.has(positionKey(cell)));
  }
  if (patternSelectionIsOrdered(action)) {
    return selectionPatterns(action).some((pattern) => pattern.length === chosen.length
      && chosen.every((cell, index) => sameCell(cell, pattern[index])));
  }
  return matchingSelectionPatterns(action, chosen).some((pattern) => cellsMatchExactly(pattern, chosen));
}

export function fieldEffectsByCell() {
  const map = new Map();
  fieldEffects().forEach((effect) => {
    (effect.cells || []).forEach((cell) => {
      const key = positionKey(cell);
      if (!map.has(key)) {
        map.set(key, []);
      }
      map.get(key).push(effect);
    });
  });
  for (const [cell, effects] of map) map.set(cell, cellFieldEffects(effects));
  return map;
}

export function fieldEffectMarker(effect) {
  if (isCrowPressure(effect)) return "威压";
  const marker = String(effect?.board_marker || effect?.name || "").trim();
  return marker ? marker.slice(0, 2) : "场";
}

function isCrowPressure(effect) {
  return effect?.name === "超级信鸦威压" || effect?.name === "报信乌鸦威压";
}

// A single tile badge indicates coverage, not a stack count. The hero and
// its summons may contribute differently. Keep the original field list intact.
export function cellFieldEffects(effects) {
  const pressure = effects.filter(isCrowPressure);
  if (!pressure.length) return effects;
  const marker = {
    board_marker:"威压",
    name:[...new Set(pressure.map(effect => effect.name))].join("、"),
    description:[...new Set(pressure.map(effect => effect.description).filter(Boolean))].join("\n"),
  };
  const markers = effects.filter(effect => !isCrowPressure(effect));
  markers.splice(effects.indexOf(pressure[0]), 0, marker);
  return markers;
}

export function actionManaLabel(action) {
  if (action.kind !== "skill") return "";
  const options = skillPaymentOptions(action);
  if (options?.length > 1) return "可选免费或付费";
  if (options?.length === 1 && options[0].label) return options[0].label;
  if (action.mana_cost_text) return action.mana_cost_text;
  return action.mana_cost > 0 ? `费 ${trimNumber(action.mana_cost)} 魔` : "不费魔";
}

export function actionTierLabel(action) {
  if (action.kind !== "skill") return "基础动作";
  if (action.timing === "instant") return "随时技能";
  if (action.timing !== "active") return "被动技能";
  if (action.max_uses_per_battle === 1) return "大招";
  return "普通技能";
}

export function actionLimitLabel(action) {
  if (action.kind === "chain_skip") return "仅本次连锁";
  if (action.kind !== "skill") {
    return action.kind === "attack" ? "按本回合攻击次数上限" : "每回合一次";
  }
  if (action.window_total_uses != null && action.window_rounds != null) {
    const base = `每${trimNumber(action.window_rounds)}轮最多 ${trimNumber(action.window_total_uses)} 次`;
    if (action.window_active) {
      return `${base}（当前窗口剩余 ${trimNumber(action.window_remaining_uses || 0)} 次）`;
    }
    return base;
  }
  if (Number(action.cooldown_turns) > 0) return `每${trimNumber(action.cooldown_turns)}轮一次`;
  if (action.max_uses_per_turn == null) return "每回合次数不限";
  return `每回合最多 ${action.max_uses_per_turn} 次`;
}

// Board input must always use the staged action. A button's hover is an
// explicit, read-only query and must never change which clicks are legal.
export function currentPreview(action = selectedAction()) {
  if (isGameOver()) {
    return { cellKeys: new Set(), targetIds: new Set(), secondaryCellKeys: new Set(), destinationCellKeys: new Set() };
  }
  const placement = boardChoice(state.battle?.pending_damage_choice);
  if (placement && (canInteract() || state.battleSubmitting)) {
    const tied = placement.cells.get(state.stagedPayload?.choiceCell) || [];
    return {
      cellKeys: new Set(placement.cells.keys()),
      targetIds: new Set(tied.map(entry => entry.unitId)),
      secondaryCellKeys: positionsToSet(placement.path),
      destinationCellKeys: new Set(tied.length ? [state.stagedPayload.choiceCell] : []),
      placement,
    };
  }
  if (isRespawnMode()) {
    return {
      cellKeys: positionsToSet(currentRespawnPrompt()?.options || []),
      targetIds: new Set(),
      secondaryCellKeys: positionsToSet(currentRespawnPrompt()?.origin ? [currentRespawnPrompt().origin] : []),
      destinationCellKeys: new Set(),
    };
  }
  if (action && skillPaymentPending(action)) {
    return { cellKeys: new Set(), targetIds: new Set(), secondaryCellKeys: new Set(), destinationCellKeys: new Set() };
  }
  if (["mimic_skill", "ancient_fusion", "unit_skill_multi", "unit_skill_declare"].includes(action?.preview?.selection?.mode)) {
    return { cellKeys: new Set(), targetIds: new Set(), secondaryCellKeys: new Set(), destinationCellKeys: new Set() };
  }
  if (!action) {
    if (isChainMode()) {
      const queued = state.battle?.pending_chain?.queued_action;
      const targetIds = (queued?.target_unit_ids || []).filter((id) => unitIsSelectableTarget(unitById(id)));
      return {
        cellKeys: positionsToSet(queued?.target_cells || []),
        targetIds: targetIdsToSet(targetIds),
        secondaryCellKeys: new Set(),
        destinationCellKeys: new Set(),
      };
    }
    return { cellKeys: new Set(), targetIds: new Set(), secondaryCellKeys: new Set(), destinationCellKeys: new Set() };
  }

  if (state.selectedActionCode === "mana_pull" && state.stagedPayload?.targetUnitId) {
    const target = stagedTarget();
    return {
      cellKeys: positionsToSet(descentMomentDestinations(action, target)),
      targetIds: new Set(target ? [target.id] : []),
      secondaryCellKeys: positionsToSet(target?.position ? [target.position] : []),
      destinationCellKeys: new Set(),
    };
  }

  if (state.selectedActionCode === "descent_moment" && state.stagedPayload?.targetUnitId) {
    const target = stagedTarget();
    return {
      cellKeys: positionsToSet(descentMomentDestinations(action, target)),
      targetIds: new Set(target ? [target.id] : []),
      secondaryCellKeys: positionsToSet(target ? unitOccupiedCells(target) : []),
      destinationCellKeys: new Set(),
    };
  }

  if (action.preview?.destinations_by_target && state.stagedPayload?.targetUnitId) {
    const target = stagedTarget();
    return {
      cellKeys: positionsToSet(descentMomentDestinations(action, target)),
      targetIds: new Set(target ? [target.id] : []),
      secondaryCellKeys: positionsToSet(target ? unitOccupiedCells(target) : []),
      destinationCellKeys: positionsToSet(descentMomentDestinations(action, target)),
    };
  }

  if (crowFormationSelection(action)) {
    const targetId = stagedCrowFormationTargetId(action);
    const ravenIds = targetId ? (action.preview?.raven_ids_by_target?.[targetId] || []) : [];
    const available = targetId ? [targetId, ...ravenIds] : (action.preview?.target_unit_ids || []);
    return {
      cellKeys: positionsToSet(previewCellsForTargetIds(available)),
      targetIds: targetIdsToSet(available),
      secondaryCellKeys: positionsToSet(previewCellsForTargetIds([targetId, ...stagedCrowFormationRavenIds(action)])),
      destinationCellKeys: new Set(),
    };
  }

  const filteredTargetIds = (action.preview?.target_unit_ids || []).filter((id) => unitIsSelectableTarget(unitById(id)));
  if (action.code === "backstep_shot" && isChainMode()) {
    const retreatCell = stagedBackstepRetreatCell(action);
    if (!retreatCell) {
      return {
        cellKeys: positionsToSet(action.preview?.cells || []),
        targetIds: new Set(),
        secondaryCellKeys: positionsToSet(action.preview?.secondary_cells || []),
        destinationCellKeys: new Set(),
      };
    }
    const followUpTargetIds = backstepFollowUpTargetIds(action, retreatCell)
      .filter((id) => unitIsSelectableTarget(unitById(id)));
    return {
      cellKeys: new Set(),
      targetIds: targetIdsToSet(followUpTargetIds),
      secondaryCellKeys: positionsToSet([...(action.preview?.secondary_cells || []), retreatCell]),
      destinationCellKeys: new Set(),
    };
  }
  if (attackChoicePatternSelection(action)) {
    const choice = stagedPatternChoiceCode(action);
    if (!choice) {
      return { cellKeys: new Set(), targetIds: new Set(), secondaryCellKeys: new Set(), destinationCellKeys: new Set() };
    }
    const choiceEntry = (attackChoicePatternSelection(action).choices || []).find(
      (entry) => String(entry.code || "") === choice,
    );
    const directionCells = [];
    const seen = new Set();
    (choiceEntry?.patterns || []).forEach((pattern) => {
      normalizedPatternCells(pattern).forEach((cell) => {
        const key = positionKey(cell);
        if (seen.has(key)) return;
        seen.add(key);
        directionCells.push(cell);
      });
    });
    const allowedIds = new Set((action.preview?.target_unit_ids || []).map((id) => String(id)));
    const targetIds = unitIdsAtCells(directionCells).filter((id) => (
      allowedIds.has(id) && unitIsSelectableTarget(unitById(id))
    ));
    return {
      cellKeys: positionsToSet(directionCells),
      targetIds: targetIdsToSet(targetIds),
      secondaryCellKeys: new Set(),
      destinationCellKeys: positionsToSet((action.preview?.pattern_destinations || [])
        .filter((entry) => String(entry.choice_code || "") === choice)
        .flatMap((entry) => entry.destination_cells || [])),
    };
  }
  if (movePathSelection(action)) {
    const chosenCells = stagedMovePath(action);
    const unit = selectedUnit();
    const interactive = state.selectedActionCode === action.code && canInteract();
    if (unit?.position && unitHasLargeFootprint(unit)) {
      const plan = largeMovePlan(action, unit, chosenCells, interactive);
      return {
        cellKeys: positionsToSet(plan.steps.map(step => step.point)), targetIds: new Set(),
        secondaryCellKeys: new Set(),
        destinationCellKeys: positionsToSet(chosenCells.length ? unitFootprintCellsAt(unit, plan.head) : []),
        largeMove: interactive ? plan : null,
        moveRoutes: plan.routes, moveSpent: plan.spent,
      };
    }
    const plan = planMove(action.preview, unit?.position, chosenCells, undefined, interactive);
    const activeCells = plan ? plan.steps.map(step => step.anchor) : nextMovePathCells(action, chosenCells);
    const secondaryCells = chosenCells.length
      ? chosenCells
      : (selectedUnit()?.position ? [selectedUnit().position] : []);
    const finalAnchors = chosenCells.length ? [chosenCells[chosenCells.length - 1]] : activeCells;
    return {
      cellKeys: positionsToSet(activeCells),
      moveRoutes: plan?.routes, moveSpent: plan?.spent,
      targetIds: new Set(),
      secondaryCellKeys: positionsToSet(secondaryCells),
      destinationCellKeys: positionsToSet(finalAnchors),
    };
  }
  if (unitPathSelection(action)) {
    const target = unitById(stagedUnitPathTargetId(action));
    const chosen = stagedUnitPath(action);
    const next = target ? nextUnitPathCells(action, chosen) : [];
    return {
      cellKeys: positionsToSet(next),
      targetIds: targetIdsToSet(action.preview?.target_unit_ids || []),
      secondaryCellKeys: positionsToSet([...(target?.position ? [target.position] : []), ...chosen]),
      destinationCellKeys: positionsToSet(chosen.length ? unitFootprintCellsAt(target, chosen[chosen.length - 1]) : []),
    };
  }
  if (skillPathSelection(action)) {
    const chosen = stagedSkillPath(action);
    return {
      cellKeys: positionsToSet(nextSkillPathCells(action, chosen)),
      targetIds: new Set(),
      secondaryCellKeys: positionsToSet([...unitOccupiedCells(selectedUnit()), ...chosen]),
      destinationCellKeys: new Set(),
    };
  }
  if (patternSelection(action)) {
    const chosenCells = stagedPatternCells(action);
    const activeCells = nextPatternSelectionCells(action, chosenCells);
    const selectedPaths = chosenCells.length ? (action.preview?.pattern_destinations || [])
      .filter((entry) => {
        if (entry.choice_code && String(entry.choice_code) !== stagedPatternChoiceCode(action)) return false;
        const patternKeys = positionsToSet(entry.pattern || []);
        return chosenCells.every((cell) => patternKeys.has(positionKey(cell)));
      }) : [];
    const destinations = selectedPaths.flatMap((entry) => entry.destination_cells || []);
    const cloneCells = action.code === "surprise_step"
      ? selectedPaths.flatMap((entry) => entry.clone_cells || []) : [];
    return {
      cellKeys: positionsToSet(activeCells),
      targetIds: new Set(),
      secondaryCellKeys: positionsToSet([...chosenCells, ...cloneCells]),
      destinationCellKeys: positionsToSet(destinations),
    };
  }
  if (multiUnitSelection(action)) {
    const chosenIds = stagedMultiTargetIds(action);
    return {
      cellKeys: positionsToSet(previewCellsForTargetIds(filteredTargetIds)),
      targetIds: targetIdsToSet(filteredTargetIds),
      secondaryCellKeys: positionsToSet(previewCellsForTargetIds(chosenIds)),
      destinationCellKeys: new Set(),
    };
  }
  if (unitCellsSelection(action)) {
    const placements = stagedUnitCellsPlacements(action);
    const selectedId = stagedUnitCellsTargetId(action);
    const candidates = unitCellsSelection(action).candidates || [];
    const candidate = candidates.find((entry) => String(entry.id) === selectedId);
    const occupied = positionsToSet(placements);
    const canAdd = placements.length < Number(unitCellsSelection(action).max_targets || 1);
    return {
      cellKeys: positionsToSet(canAdd ? (candidate?.cells || []).filter((cell) => !occupied.has(positionKey(cell))) : []),
      targetIds: targetIdsToSet(candidates.filter((entry) => canAdd && !placements.some((placed) => String(placed.id) === String(entry.id)))
        .map((entry) => String(entry.id))),
      secondaryCellKeys: positionsToSet(placements),
      destinationCellKeys: positionsToSet(placements),
    };
  }
  if (unitDirectionSelection(action)) {
    const chosenId = stagedUnitDirectionTargetId(action);
    return {
      cellKeys: positionsToSet(previewCellsForTargetIds(filteredTargetIds)),
      targetIds: targetIdsToSet(filteredTargetIds),
      secondaryCellKeys: positionsToSet(previewCellsForTargetIds(chosenId ? [chosenId] : [])),
      destinationCellKeys: new Set(),
    };
  }
  if (cellDirectionSelection(action)) {
    const cell = stagedCellDirectionCell(action);
    const choiceCode = stagedCellDirectionCode(action);
    const hitCells = directionArea(action, cell, choiceCode ? {code: choiceCode} : stagedCellDirection(action));
    return {
      cellKeys: positionsToSet(action.preview?.cells || []),
      targetIds: new Set(),
      secondaryCellKeys: positionsToSet(cell ? [cell] : []),
      destinationCellKeys: positionsToSet(hitCells || []),
    };
  }
  if (directionOnlySelection(action)) {
    return { cellKeys: positionsToSet(action.preview?.cells || []), targetIds: new Set(),
      secondaryCellKeys: new Set(), destinationCellKeys: new Set() };
  }
  if (statCellSelection(action)) {
    const chosenCells = stagedStatCells(action);
    const required = statCellRequired(action);
    const chosenKeys = positionsToSet(chosenCells);
    const activeCells = required > chosenCells.length
      ? (action.preview?.cells || []).filter((cell) => !chosenKeys.has(positionKey(cell)))
      : [];
    return {
      cellKeys: positionsToSet(activeCells),
      targetIds: targetIdsToSet(filteredTargetIds),
      secondaryCellKeys: positionsToSet([...(action.preview?.secondary_cells || []), ...chosenCells]),
      destinationCellKeys: new Set(),
    };
  }
  if (optionSelection(action)) {
    const rectangles = rectangleOptions(optionSelection(action));
    if (rectangles) {
      return {cellKeys:rectangles.cellKeys, targetIds:new Set(), secondaryCellKeys:new Set(), destinationCellKeys:new Set()};
    }
    const growth = growthPlan(action);
    if (growth) {
      return {growth, cellKeys:new Set(growth.cells.keys()), targetIds:new Set(),
        secondaryCellKeys:new Set(), destinationCellKeys:new Set()};
    }
    const chosen = stagedOptionTargetId(action);
    return {
      cellKeys: positionsToSet(previewCellsForTargetIds(filteredTargetIds)),
      targetIds: targetIdsToSet(filteredTargetIds),
      secondaryCellKeys: positionsToSet(previewCellsForTargetIds(chosen ? [chosen] : [])),
      destinationCellKeys: new Set(),
    };
  }
  if (bodyDirectionSelection(action)) {
    const chosenCells = stagedBodyCells(action);
    return {
      cellKeys: positionsToSet(action.preview?.cells || []),
      targetIds: new Set(),
      secondaryCellKeys: positionsToSet(chosenCells),
      destinationCellKeys: new Set(),
    };
  }
  if (reviveUnitCellSelection(action)) {
    const selectedCell = stagedReviveCell(action);
    return {
      cellKeys: positionsToSet(reviveSelectionCells(action)),
      targetIds: new Set(),
      secondaryCellKeys: positionsToSet([...(action.preview?.secondary_cells || []), ...(selectedCell ? [selectedCell] : [])]),
      destinationCellKeys: new Set(),
    };
  }
  const useDirectTargetCells = action.kind === "attack"
    || (action.preview?.requires_target && ["ally", "enemy", "unit"].includes(action.target_mode));
  const previewCells = useDirectTargetCells
    ? (action.preview?.cells?.length ? action.preview.cells : previewCellsForTargetIds(filteredTargetIds))
    : (action.preview?.cells || []);

  return {
    cellKeys: positionsToSet(previewCells),
    targetIds: targetIdsToSet(filteredTargetIds),
    secondaryCellKeys: positionsToSet(action.preview?.secondary_cells || []),
    destinationCellKeys: new Set(),
  };
}

function manaPullDestinations(target) {
  if (!target?.position || !state.battle) return [];
  const results = [];
  const directions = [
    [-1, -1], [-1, 0], [-1, 1],
    [0, -1], [0, 1],
    [1, -1], [1, 0], [1, 1],
  ];
  directions.forEach(([dx, dy]) => {
    let current = { ...target.position };
    for (let step = 0; step < 3; step += 1) {
      current = { x: current.x + dx, y: current.y + dy };
      if (
        current.x < 0 ||
        current.y < 0 ||
        current.x >= state.battle.board.width ||
        current.y >= state.battle.board.height
      ) {
        break;
      }
      const occupied = allUnits().some(
        (unit) => !unit.banished && unit.position && unit.id !== target.id && unitOccupiedCells(unit).some((cell) => cell.x === current.x && cell.y === current.y),
      );
      if (occupied) break;
      results.push(current);
    }
  });
  return results;
}

function descentMomentDestinations(action, target) {
  if (!action || !target) return [];
  const mapping = action.preview?.destinations_by_target || {};
  const cells = mapping[target.id] || [];
  return Array.isArray(cells) ? cells : [];
}

export function actionNeedsTarget(action) {
  if (!action) return false;
  if (isChainMode()) return Boolean(action.preview?.requires_target);
  if (action.kind === "move" || action.kind === "attack") return true;
  // Self casts can still require an option (e.g. which trait to suspend).
  // Keep this in the player input path, independent of AI target generation.
  return Boolean(action.preview?.requires_target || optionSelection(action) || skillPaymentOptions(action));
}

export function hasCancelableTargetSelection() {
  if (!canInteract() || isRespawnMode()) return false;
  const action = selectedAction();
  return Boolean(action && (actionNeedsTarget(action) || (isChainMode() && !state.battle.pending_damage_choice)));
}

export function isBoardTargetSelectionActive() {
  if (!canInteract()) return false;
  if (isRespawnMode() || isBoardChoice(state.battle?.pending_damage_choice)) return true;
  const action = selectedAction();
  return Boolean(action && actionNeedsTarget(action));
}

export function canCompleteTargetSelection() {
  if (!canInteract() || isRespawnMode()) return false;
  const action = selectedAction();
  if (!action) return false;
  if (skillPaymentPending(action)) return false;
  if (isChainMode()) {
    if (state.battle.pending_damage_choice || state.selectedUnitId !== state.battle.pending_chain.current_unit_id) return false;
    if (!actionNeedsTarget(action)) return action.kind !== "chain_skip";
    const target = state.stagedPayload?.chainTarget;
    if (target) {
      const preview = currentPreview();
      return target.target_unit_id ? preview.targetIds.has(target.target_unit_id)
        : preview.cellKeys.has(positionKey(target));
    }
  }
  if (skillPaymentOnly(action)) return true;
  if (action.code === "backstep_shot" && isChainMode()) return backstepSelectionCanComplete(action);
  if (action.code === "heaven_punishment") {
    if (!patternSelectionCanComplete(action)) return false;
    const target = (action.preview?.heaven_punishment_targets || []).find(
      (entry) => entry.unit_id === state.stagedPayload?.heavenTarget,
    );
    if (!target?.skills?.some((entry) => entry.code === state.stagedPayload?.heavenSkill)) return false;
    const area = positionsToSet(stagedPatternCells(action));
    return unitOccupiedCells(unitById(target.unit_id)).some((cell) => area.has(positionKey(cell)));
  }
  if (movePathSelection(action)) return movePathCanComplete(action);
  if (skillPathSelection(action)) return stagedSkillPath(action).length === Number(skillPathSelection(action).max_steps);
  if (unitPathSelection(action)) {
    const target = unitById(stagedUnitPathTargetId(action));
    const chosen = stagedUnitPath(action);
    return Boolean(target && chosen.length === Number(unitPathSelection(action).max_steps)
      && nextUnitPathCells(action, chosen.slice(0, -1)).some(cell => sameCell(cell, chosen.at(-1))));
  }
  if (crowFormationSelection(action)) {
    const target = stagedCrowFormationTargetId(action);
    const selected = stagedCrowFormationRavenIds(action);
    const available = action.preview?.raven_ids_by_target?.[target] || [];
    return Boolean(target && (action.preview?.target_unit_ids || []).includes(target)
      && selected.length === Number(crowFormationSelection(action).count)
      && selected.every((id) => available.includes(id)));
  }
  if (patternSelection(action)) return patternSelectionCanComplete(action);
  if (multiUnitSelection(action)) return multiUnitSelectionCanComplete(action);
  if (unitCellsSelection(action)) {
    const placements = stagedUnitCellsPlacements(action);
    const selection = unitCellsSelection(action);
    const candidates = selection.candidates || [];
    return placements.length >= Number(selection.min_targets || 1)
      && placements.length <= Number(selection.max_targets || placements.length)
      && placements.every((entry, index) => candidates.some((candidate) => String(candidate.id) === String(entry.id)
        && (candidate.cells || []).some((cell) => sameCell(cell, entry))
        && placements.findIndex((other) => String(other.id) === String(entry.id)) === index
        && placements.findIndex((other) => sameCell(other, entry)) === index));
  }
  if (unitDirectionSelection(action)) {
    const targetId = stagedUnitDirectionTargetId(action);
    return Boolean(targetId && stagedUnitDirection(action)
      && (action.preview?.target_unit_ids || []).includes(targetId));
  }
  if (cellDirectionSelection(action)) {
    const cell = stagedCellDirectionCell(action);
    if (!cell || !(action.preview?.cells || []).some((entry) => sameCell(entry, cell))) return false;
    const options = cellDirectionOptions(action, cell);
    const choiceCode = stagedCellDirectionCode(action);
    if (options.some((entry) => entry.code)) {
      return Boolean(choiceCode && options.some((entry) => entry.code === choiceCode));
    }
    const direction = stagedCellDirection(action);
    return Boolean(direction && options.some((entry) =>
        Number(entry.dx) === direction.dx && Number(entry.dy) === direction.dy));
  }
  if (directionOnlySelection(action)) {
    const direction = stagedDirectionOnly(action);
    return Boolean(direction && (directionOnlySelection(action).directions || []).some((entry) =>
      Number(entry.dx) === direction.dx && Number(entry.dy) === direction.dy));
  }
  if (statCellSelection(action)) return statCellSelectionCanComplete(action);
  if (optionSelection(action)) {
    const selection = optionSelection(action);
    const option = stagedOptionCode(action);
    const target = stagedOptionTargetId(action);
    if (selection.requires_unit && !(action.preview?.target_unit_ids || []).includes(target)) return false;
    return Boolean(option) && optionEntries(action).some(entry => !entry.disabled && String(entry.code) === option);
  }
  if (bodyDirectionSelection(action)) return bodyDirectionSelectionCanComplete(action);
  if (reviveUnitCellSelection(action)) return reviveUnitCellSelectionCanComplete(action);
  return false;
}

export function actionLabel(action) {
  if (action.kind === "move") return "\u79fb";
  if (action.kind === "attack") return "\u653b";
  if (action.kind === "chain_skip") return "\u5426";
  return actionTitle(action) || action.code || "技能";
}

export function actionTitle(action) {
  return action.action_name || action.name;
}

export function actionTimingLabel(action) {
  if (action.kind === "chain_skip") return "放弃";
  const mapping = {
    active: "速度1",
    passive: "速度2",
    reaction: "速度2",
    instant: "速度3",
  };
  return mapping[action.timing] || `速度${action.chain_speed}`;
}

export function currentRoomSeat() {
  return state.room?.seats?.find((seat) => seat.player_id === viewerPlayerId()) || null;
}

export function controllerTypeLabel(seat) {
  if (!seat) return "";
  if (seat.is_ai || seat.controller_type === "ai") return "AI";
  if (seat.is_human || seat.controller_type === "human") return "真人";
  return "开放";
}

export function seatIdentityLabel(seat) {
  if (!seat) return "";
  return `席位 ${seat.player_id} · ${seat.team_name || battleTeamLabel(seat.team_id)} · ${controllerTypeLabel(seat)}`;
}

export function editableRoomSeat() {
  const viewerSeat = currentRoomSeat();
  if (!viewerSeat) return null;
  const requestedSeatId = Number(state.roomEditSeatId || viewerSeat.player_id);
  const targetSeat = (state.room?.seats || []).find((seat) => seat.player_id === requestedSeatId) || viewerSeat;
  if (targetSeat.player_id === viewerSeat.player_id) return targetSeat;
  if (state.room?.viewer_is_host && targetSeat.is_ai) return targetSeat;
  return viewerSeat;
}

export function setRoomEditSeat(seatId) {
  state.roomEditSeatId = Number(seatId || 0) || viewerPlayerId();
}

export function seatHeroCount(seat, heroCode) {
  return Number(seat?.hero_counts?.[heroCode] || 0);
}

export function seatHeroTotalCount(seat) {
  return Number(seat?.hero_total_count || 0);
}

export function randomRoomRosterSize(room = state.room) {
  return Math.max(1, Number(room?.random_roster_size || 1));
}

export function randomRoomFallbackSummary(room = state.room) {
  const count = randomRoomRosterSize(room);
  return `开局后各随机分配 ${count} 个不重复武将`;
}

export function sanitizeRandomRosterSizeInput(value) {
  return String(value ?? "").replace(/\D/g, "");
}

export function seatHeroSummary(seat, { randomFallback = false, randomRoom = state.room } = {}) {
  if (randomFallback && seat?.occupied && !seat.hero_summary) return randomRoomFallbackSummary(randomRoom);
  if (!seat) return "";
  if (seat.hero_summary) return seat.hero_summary;
  if (randomFallback && seat.occupied) return randomRoomFallbackSummary(randomRoom);
  return "未选择";
}

export function roomSummaries() {
  return state.rooms || [];
}

function fallbackJoinName() {
  return effectiveProfileName();
}
