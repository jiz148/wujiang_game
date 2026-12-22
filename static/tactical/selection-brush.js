// Only stage values the existing single-click selectors accept. An entire
// stroke stays local until release, so a cancelled drag never spends an action.
import { selectedUnit, unitHasLargeFootprint, unitOccupiedCells, unitById, activeOccupantAt } from '../core/net.js';
import { positionsToSet, positionKey } from './vfx.js';
import { planMove } from './move-routes.js';
import {
  attackChoicePatternSelection, bodyDirectionSelection, choicePatternSelection,
  currentPreview, movePathAnchorForClickedCell, movePathSelection, multiUnitSelection,
  nextPatternSelectionCells, nextSkillPathCells, nextUnitPathCells, patternSelection,
  patternSelectionIsOrdered, sameCell, selectionPatterns, setStagedBodyCells,
  setStagedMovePath, setStagedMultiTargetIds, setStagedPatternCells, setStagedSkillPath,
  setStagedStatCells, setStagedUnitPath, skillPathSelection, skillPaymentPending,
  stagedBodyCells, stagedMovePath, stagedMultiTargetIds, stagedPatternCells, stagedOptionCode, setStagedOptionCode,
  stagedPatternChoiceCode, stagedSkillPath, stagedStatCells, stagedUnitPath,
  stagedUnitPathTargetId, statCellRequired, statCellSelection, unitPathSelection,
} from './targeting.js';
import { rangeShapes, rectangleOptions } from './range-shapes.js';
import { rangeCoverage } from './range-picker.js';

export function selectionBrush(action) {
  if (!action || skillPaymentPending(action) || attackChoicePatternSelection(action)) return null;
  const selection = action.preview?.selection;
  if (!selection) return null;
  const rectangles = rectangleOptions(selection);
  if (rectangles) {
    return {shapes:rectangles, rectangle:true, values:selection.cells_by_option[stagedOptionCode(action)] || [],
      apply: cells => setStagedOptionCode(rectangles.byArea.get(cells)?.code)};
  }
  if (movePathSelection(action)) {
    if (unitHasLargeFootprint(selectedUnit())) return null; // Its aim may differ from its anchor.
    const origin = selectedUnit()?.position;
    return {values: stagedMovePath(action), apply: setStagedMovePath, path: true, limit:selection.max_steps,
      moveRoutes:currentPreview(action).moveRoutes,
      moveCost:values => planMove(action.preview, origin, values, undefined, false)?.spent,
      next: (p, path) => movePathAnchorForClickedCell(action, p, path)};
  }
  if (skillPathSelection(action) || unitPathSelection(action)) {
    const skill = skillPathSelection(action);
    const target = skill ? selectedUnit() : unitById(stagedUnitPathTargetId(action));
    if (!target?.position) return null;
    const next = skill ? nextSkillPathCells : nextUnitPathCells;
    return {values: skill ? stagedSkillPath(action) : stagedUnitPath(action),
      apply: skill ? setStagedSkillPath : setStagedUnitPath, path:true, limit:selection.max_steps,
      origin:target.position, unitPath:!skill, options:path => next(action, path),
      next: (p, path) => next(action, path).find(q => sameCell(q, p))};
  }
  if (patternSelection(action)) {
    if (choicePatternSelection(action) && !stagedPatternChoiceCode(action)) return null;
    const ordered = patternSelectionIsOrdered(action);
    const shapes = !ordered && action.kind !== "move" && !action.preview.pattern_destinations?.length
      ? rangeShapes(action, selectionPatterns(action), unitOccupiedCells(selectedUnit()),
        rangeCoverage(action, selectedUnit())) : null;
    return {values: stagedPatternCells(action), apply:setStagedPatternCells, shapes,
      ordered, limit:selection.required_cells,
      options:cells => nextPatternSelectionCells(action, cells),
      next: (p, cells) => nextPatternSelectionCells(action, cells).find(q => sameCell(q, p))};
  }
  if (statCellSelection(action) || bodyDirectionSelection(action)) {
    const stat = statCellSelection(action);
    const allowed = positionsToSet(action.preview.cells || []);
    const limit = stat ? statCellRequired(action) : allowed.size;
    return {values: stat ? stagedStatCells(action) : stagedBodyCells(action),
      apply: stat ? setStagedStatCells : setStagedBodyCells, limit,
      next: (p, cells) => cells.length < limit && allowed.has(positionKey(p)) ? p : null};
  }
  if (multiUnitSelection(action)) {
    const limit = Number(selection.max_targets || Infinity);
    const allowed = currentPreview().targetIds;
    return {values: stagedMultiTargetIds(action), apply:setStagedMultiTargetIds,
      limit:Number.isFinite(limit) ? limit : null, units:true,
      next: (p, ids) => {
        const id = activeOccupantAt(p.x, p.y)?.id;
        return ids.length < limit && allowed.has(id) ? id : null;
      }};
  }
  return null;
}

export function brushCells(brush, values = brush.values) {
  return brush.units ? values.flatMap(id => unitOccupiedCells(unitById(id))) : values;
}

// Fast pointer moves can cross several cells between two browser events.
export function strokeCells(start, end) {
  const dx = end.x - start.x;
  const dy = end.y - start.y;
  const steps = Math.max(Math.abs(dx), Math.abs(dy));
  return Array.from({length:steps}, (_, i) => ({
    x: Math.round(start.x + dx * (i+1)/steps), y: Math.round(start.y + dy * (i+1)/steps)
  }));
}

export function extendStroke(brush, values, p) {
  if (brush.path) {
    if (sameCell(values.at(-1) || brush.origin, p)) return true;
    if (sameCell(values.at(-2), p)) {
      values.pop();
      return true;
    }
  }
  const item = brush.next(p, values);
  if (!item) return false;
  if (!brush.path && values.some(value => brush.units ? value === item : sameCell(value, item))) return true;
  values.push(item);
  return true;
}

export function pathRejectReason(brush, values, cell) {
  if (!brush) return "请重新选择目标";
  if (brush.limit && values.length >= brush.limit) return "已选满，可完成选择或撤回";
  const head = values.at(-1) || brush.origin;
  if (head && Math.max(Math.abs(cell.x - head.x), Math.abs(cell.y - head.y)) > 1)
    return "不能跳格，请从" + (values.length ? "上一步" : "起点") + "旁的亮格继续";
  if (!brush.options(values).length) return values.length ? "没有可选下一格，请撤回" : "没有可走格，请换目标";
  return brush.unitPath ? "此步无法通过，请沿亮格绕行" : "请沿亮格连续选择，不能重复";
}
