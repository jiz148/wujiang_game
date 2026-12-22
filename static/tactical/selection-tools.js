// Selection controls stay outside the camera, with their anchor in board coordinates.
import { $ } from '../core/dom.js';
import { state, ui } from '../core/state.js';
import { canInteract, isChainMode, selectedUnit, unitHasLargeFootprint } from '../core/net.js';
import { selectedAction, positionKey } from './vfx.js';
import { actionNeedsTarget, sameCell, setStagedUnitPathTargetId, stagedUnitPathTargetId,
  stagedPatternChoiceCode, stagedSkillPaymentCode, unitPathSelection } from './targeting.js';
import { brushCells, extendStroke, pathRejectReason, selectionBrush, strokeCells } from './selection-brush.js';
import { vectorHeading } from './compass.js';
import { renderRangePicker } from './range-picker.js';
import { selectionOutcome } from './outcome-preview.js';
import { showMoveReach } from './action-aim.js';
import { panelMarks, pairChoiceTools } from './board-panel.js';

let current = null;
let stroke = null;
let recentTouchStroke = null;
let refresh;

function identity(action) {
  return JSON.stringify([state.room?.room_id, state.room?.match_id, state.room?.input_version, state.battle?.turn_number,
    state.battle?.pending_chain?.current_unit_id, state.selectedUnitId, state.selectedActionCode,
    action?.code, stagedPatternChoiceCode(action), stagedSkillPaymentCode(action), stagedUnitPathTargetId(action)]);
}

function square(p) {
  return p && $("board").querySelector(`.cell[data-x="${p.x}"][data-y="${p.y}"]`);
}

function aimedPoint(event) {
  const target = event.target.closest?.(".cell, .board-piece");
  if (!target) return null;
  const p = {x:Number(target.dataset.x), y:Number(target.dataset.y)};
  return Number.isInteger(p.x) && Number.isInteger(p.y) ? p : null;
}

function boardPoint(event) {
  // Reading the rendered pitch accounts for zoom, camera pan, gaps and phone layout.
  const board = $("board");
  const a = board.children[0].getBoundingClientRect();
  const {width, height} = state.battle.board;
  const b = board.children[width * height - 1].getBoundingClientRect();
  const x = (event.clientX - a.left - a.width/2) / ((b.left - a.left)/(width-1) || a.width);
  const y = (event.clientY - a.top - a.height/2) / ((b.top - a.top)/(height-1) || a.height);
  const cell = {x: Math.round(x), y: Math.round(y)};
  if (cell.x < 0 || cell.y < 0 || cell.x >= width || cell.y >= height) return null;
  return {cell, dx:x-cell.x, dy:y-cell.y};
}

function alternatives(hit, start) {
  return current.brush.shapes.at(hit.cell, hit.dx, hit.dy, start);
}

function sameArea(left, right) {
  return left.length === right.length && left.every(p => right.some(q => p.x === q.x && p.y === q.y));
}

function addMark(layer, p) {
  const mark = document.createElement("i");
  mark.style.gridColumn = String(p.x + 1);
  mark.style.gridRow = String(p.y + 1);
  layer.append(mark);
  return mark;
}

function arrow(from, to) {
  return from && to ? vectorHeading(Math.sign(to.x-from.x), Math.sign(to.y-from.y))?.arrow || "" : "";
}

// A forced move may revisit the start or any earlier step. Put its visit
// numbers on one badge, rather than stacking opaque labels on one square.
function paintTrail(layer, cells, brush) {
  const marks = new Map();
  function label(p, text) {
    const key = positionKey(p);
    const mark = marks.get(key) || addMark(layer, p);
    marks.set(key, mark);
    mark.dataset.trail = [mark.dataset.trail, text].filter(Boolean).join("·");
    return mark;
  }
  if (brush.origin) label(brush.origin, "起").classList.add("is-start");
  for (const [i, cell] of cells.entries()) {
    const mark = label(cell, String(i+1));
    if (i+1 === cells.length && (brush.limit === cells.length ||
        !stroke?.active && !$("complete-targeting").disabled)) {
      mark.classList.add("is-end");
      mark.dataset.trail += "终";
    }
  }
  const head = cells.at(-1) || brush.origin;
  const next = brush.options(cells);
  if (next.length <= 8) for (const p of next) {
    const mark = marks.get(positionKey(p)) || addMark(layer, p);
    mark.dataset.nextStep = head ? arrow(head, p) : "";
  }
}

function paint(cells = [], preview = false) {
  const layer = $("selection-marks");
  if (!layer) return;
  const rectangle = current?.brush?.rectangle;
  if (rectangle) {
    const size = current.brush.shapes.byArea.get(cells);
    $("selection-note").textContent = size ? size.width + "×" + size.height + " 格"
      : stroke?.active ? "此范围不可选" : "点格或拖选两个对角";
  }
  const coverage = current?.group && current.brush.shapes.coverage?.(cells);
  const rejected = stroke?.active && stroke.grabbed && !cells.length;
  if (stroke?.active && current?.group && !rectangle) {
    // A previous pick (or a room refresh) may have left its risk on the note.
    const note = $("selection-note");
    note.classList.toggle("has-risk", Boolean(coverage?.risk || rejected));
    note.title = coverage?.names || "";
    note.textContent = !cells.length ? (stroke.grabbed ? "无法平移 · 松开复原" : "此范围不可选")
      : cells.length + "格" + (coverage?.risk ? " · 留意误伤" : "");
  }
  // Keep an invalid drop visible without treating it as a target or creating
  // extra CSS grid tracks beyond the board.
  if (rejected && stroke.last) {
    const {width, height} = state.battle.board;
    cells = stroke.grabbed.map(p => ({
      x:p.x + stroke.last.x - stroke.start.x, y:p.y + stroke.last.y - stroke.start.y,
    })).filter(p => p.x >= 0 && p.x < width && p.y >= 0 && p.y < height);
  }
  const brush = current?.brush;
  const trail = brush?.origin || brush?.ordered || (brush?.shapes?.line && !current.group);
  const anchor = current?.group && brush.shapes.line && cells.length > 1
    ? (stroke?.active && !stroke.grabbed ? stroke.start : current.cell || current.hover?.cell) : null;
  const pivot = anchor && cells.some(c => sameCell(c, anchor)) ? anchor : null;
  const key = (rejected ? "invalid" : preview ? "over" : "set") + cells.map(positionKey).join(";")
    + (trail ? current.key : pivot ? positionKey(pivot) : "")
    + (coverage ? JSON.stringify([...coverage.labels]) : "");
  if (layer.dataset.cells === key) return;
  layer.dataset.cells = key;
  layer.classList.toggle("is-hover", preview);
  layer.classList.toggle("is-rejected", Boolean(rejected));
  layer.replaceChildren();
  if (trail) {
    paintTrail(layer, cells, brush);
    return;
  }
  for (const [index, p] of cells.entries()) {
    const mark = addMark(layer, p);
    if (current?.brush?.moveRoutes && cells.length > 1) mark.dataset.moveStep = String(index + 1);
    // A straight area (e.g. 穿刺) has a pivot, not an ordered damage sequence.
    if (pivot) mark.dataset.line = sameCell(p, pivot) ? "起" : arrow(pivot,p);
    const label = coverage && coverage.labels.get(positionKey(p));
    if (label) {
      mark.dataset.areaTag = label;
      mark.classList.toggle("has-risk", Boolean(coverage.risk && /友|己/.test(label)));
    }
  }
  // After a first expansion the token is centred on the body, but its
  // original square still has to be inside each new footprint.
  if (rectangle && unitHasLargeFootprint(selectedUnit())) {
    const origin = selectedUnit().position;
    const flag = document.createElement("b");
    flag.textContent = "原点";
    flag.style.gridColumn = String(origin.x + 1);
    flag.style.gridRow = String(origin.y + 1);
    layer.append(flag);
  }
}

function showValues() {
  const brush = current?.brush;
  paint(brush ? brushCells(brush) : []);
}

function overlap(x, y, w, h, rect) {
  return Math.max(0, Math.min(x+w, rect.right) - Math.max(x,rect.left))
       * Math.max(0, Math.min(y+h, rect.bottom) - Math.max(y,rect.top));
}

// Keep the selected cells and the next legal step free. Use the empty bands
// around the board when a player has not picked anything yet.
export function selectionPosition(view, anchor, width, height, obstacles, gap = 12, board = null, pad = false) {
  const cx = (anchor.left + anchor.right)/2;
  const cy = (anchor.top + anchor.bottom)/2;
  const x = cx - width/2;
  const y = cy - height/2;
  const below = anchor.bottom + gap;
  const above = anchor.top - gap - height;
  const right = anchor.right + gap;
  const left = anchor.left - gap - width;
  const candidates = [[x,below],[x,above],[right,y],[left,y],
    [right,below],[left,below],[right,above],[left,above]];
  if (pad) {
    // The bar is often wider than the pad. Keep its inner edge flush
    // instead of letting a centred button cover the last few pixels of a cell.
    for (const u of [anchor.left, anchor.right - width]) candidates.push([u,below],[u,above]);
    // In a short landscape viewport the clear strip can be staggered
    // relative to both the pad and the selected square.
    for (const u of [x, left, right, view.left + 5, view.right - width - 5]) {
      candidates.push([u, view.top + 5], [u, view.bottom - height - 5]);
    }
    candidates.push([view.left + 5, y], [view.right - width - 5, y]);
  }
  if (board) candidates.push([x,board.top-height-6],[x,board.bottom+6],
    [board.left-width-6,y],[board.right+6,y]);
  for (const {rect, strong} of obstacles) {
    if (strong) candidates.push([x,rect.bottom+gap],[x,rect.top-height-gap],
      [rect.right+gap,y],[rect.left-width-gap,y]);
  }
  let best;
  for (let [u,v] of candidates) {
    u = Math.max(view.left+5, Math.min(u, view.right-width-5));
    v = Math.max(view.top+5, Math.min(v, view.bottom-height-5));
    let score = Math.hypot(cx-u-width/2, cy-v-height/2);
    score += 10 * overlap(u,v,width,height,anchor);
    for (const {rect, strong} of obstacles) {
      score += overlap(u,v,width,height,rect) * (strong ? 5 : .16);
    }
    if (!best || score < best.score) best = {left:u, top:v, score};
  }
  return best;
}

export function repositionSelectionTools() {
  const tools = $("selection-tools");
  if (current && !tools.hidden) place(tools, $("board-alert"));
}

function place(tools, panel) {
  const stage = $("board-stage").getBoundingClientRect();
  if (!stage.width || !stage.height) return;
  const view = {left:stage.left, right:stage.right, top:stage.top, bottom:stage.bottom};
  const dock = $("battle-right-rail");
  if (dock?.classList.contains("is-open")) {
    const r = dock.getBoundingClientRect();
    if (r.width > stage.width * .85) view.bottom = Math.min(view.bottom, r.top);
    else view.right = Math.min(view.right, r.left);
  }
  tools.style.maxWidth = Math.max(100, view.right - view.left - 10) + "px";
  const w = tools.offsetWidth;
  const h = tools.offsetHeight;
  const direction = panel.classList.contains("direction-picker");
  const choices = panel.classList.contains("is-choice-panel");
  if (choices && !current.rangeKeys && pairChoiceTools(panel, tools)) return;
  const controls = choices || direction || panel.classList.contains("large-move-panel") ? panel : null;
  const element = (direction || current.panel || choices && !current.rangeKeys) && controls ||
    square(current.brush?.origin ? current.brush.values.at(-1) || current.brush.origin : current.cell);
  const anchor = element?.getBoundingClientRect() || controls?.getBoundingClientRect()
    || square(selectedUnit()?.position)?.getBoundingClientRect();
  if (!anchor) return;
  const obstacles = [];
  for (const node of document.querySelectorAll(
    "#board-alert:not(.hidden), .battle-surrender:not(.hidden), #bp-focus:not(.hidden), .tutorial-guide:not(.hidden), #selection-marks i")) {
    if (current.rangeKeys && node.parentElement.id === "selection-marks") continue;
    if (node.offsetWidth) obstacles.push({rect:node.getBoundingClientRect(), strong:true});
  }
  const pad = controls === panel && !current.rangeKeys;
  if (pad) obstacles.push(...panelMarks(panel));
  const nodes = pad ? [] : $("board").querySelectorAll(current.rangeKeys ? ".cell" :
    ".is-preview, .is-move-stop, .is-secondary, .has-unit, .is-selected");
  for (const node of nodes) {
    // Keep all orientations free so rotating doesn't move the pad under the pointer.
    if (current.rangeKeys) {
      const covered = current.rangeKeys.has(positionKey(node.dataset));
      if (covered || node.classList.contains("has-unit")) obstacles.push({rect:node.getBoundingClientRect(), strong:covered});
      continue;
    }
    // Leave both corners available before a drag. After the pick we only
    // need the actual footprint free, so confirmation can stay nearby.
    const strong = current.brush?.rectangle && !current.cell;
    if (current.brush?.rectangle && current.cell && !node.classList.contains("has-unit")) continue;
    obstacles.push({rect:node.getBoundingClientRect(), strong});
  }
  // Leave the small origin/target badge readable under a selected ring.
  const gap = pad ? 7 : current.brush?.path && current.cell ? Math.max(12,anchor.height+13) : isChainMode() ? 32 : 20;
  const pos = selectionPosition(view, anchor, w, h, obstacles, gap, $("board").getBoundingClientRect(), pad);
  tools.style.left = Math.round(pos.left - stage.left) + "px";
  tools.style.top = Math.round(pos.top - stage.top) + "px";
}

function progress(brush, count, values = brush.values) {
  const cost = brush.moveCost?.(values);
  if (cost != null && cost !== count) return count + "步 · 移动力 " + cost + "/" + brush.limit;
  const unit = brush.units ? "人" : brush.path ? "步" : "格";
  return count + (brush.limit ? "/" + brush.limit : "") + unit;
}

export function renderSelectionTools() {
  const tools = $("selection-tools");
  if (!tools || !refresh) return;
  const action = selectedAction();
  const done = $("complete-targeting");
  const panel = $("board-alert");
  if (state.screen !== "battle" || !action || !canInteract() ||
      (done.disabled && $("cancel-targeting").disabled) || (isChainMode() && !actionNeedsTarget(action))) {
    tools.hidden = true;
    current = stroke = null;
    tools.classList.remove("is-tracing");
    $("selection-marks")?.remove();
    return;
  }
  const key = identity(action);
  if (key !== current?.key) {
    current = {key, cell:null, panel:false, manual:false};
    tools.classList.remove("is-tracing");
    stroke = null;
  }
  const brush = current.brush = selectionBrush(action);
  current.previousAim = null;
  current.group = Boolean(brush?.shapes && !current.manual);
  const count = brush?.values.length || 0;
  tools.classList.toggle("can-shift-area", Boolean(current.group && brush.shapes.shifted && count));
  const multi = brush && !current.group;
  const largePanel = panel.classList.contains("large-move-panel");
  tools.hidden = false;
  const responding = isChainMode();
  tools.classList.toggle("is-responding", responding);
  tools.classList.toggle("has-confirm", !responding && !done.disabled);
  tools.classList.toggle("is-rectangle", Boolean(brush?.rectangle));
  tools.classList.toggle("uses-pad", largePanel && (!current.cell || current.panel));
  const quote = !responding && action.kind === "skill" && (!brush || !done.disabled)
    ? selectionOutcome(action, selectedUnit()) : null;
  const outcome = $("selection-outcome");
  outcome.textContent = [quote?.cost, quote?.effect].filter(Boolean).join(" · ");
  if (action.kind === "move" && !done.disabled) showMoveReach(action, outcome);
  outcome.hidden = !outcome.textContent;
  const mode = $("selection-mode");
  const cycle = $("selection-cycle");
  mode.hidden = !brush?.shapes || brush.rectangle || count > 0;
  mode.textContent = current.group ? "逐格选" : "整片选";
  $("selection-undo").hidden = !count && !brush?.unitPath;
  $("selection-undo").textContent = current.group ? "重选" : brush?.unitPath && !count ? "换目标" : "撤回";
  const choices = current.group && count && current.cell ? brush.shapes.at(current.cell) : [];
  const index = choices.findIndex(cells => sameArea(cells, brush.values));
  const pickRange = cells => {
    if (cells && current?.brush === brush && canInteract() && identity(selectedAction()) === current.key) {
      brush.apply(cells);
      refresh();
    }
  };
  const note = $("selection-note");
  note.textContent = responding && count && brush.units ? "已选 " + count + " 人"
    : count ? progress(brush, count) : brush?.moveRoutes?.size ? "点终点寻路 · 可拖动" : current.group ? "点选或拖选 · 选后可平移" :
    multi ? (brush.path ? "拖动绘制路径" : brush.units ? "拖选单位" : "可拖选" + (brush.limit ? " · " + brush.limit + "格" : "")) : "";
  const hasPad = renderRangePicker(tools, note, current.group && brush, choices, current.cell, choices[index], pickRange);
  if (!brush && unitPathSelection(action)) note.textContent = "先点目标 · 再选 " + unitPathSelection(action).max_steps + " 步";
  if (brush?.origin) {
    note.textContent = progress(brush,count) + (count === brush.limit ? "" :
      !brush.options(brush.values).length ? " · 无可选格" : count ? " · 点亮格继续" : " · 点亮格或从起点拖动");
  } else if (brush?.shapes?.line && !count) {
    note.textContent = current.group ? "点一格选方向 · 或拖选" : "先点直线的第一格";
  }
  current.rangeKeys = hasPad ? new Set(choices.flat().map(positionKey)) : null;
  cycle.hidden = hasPad || choices.length < 2;
  cycle.textContent = (brush?.rectangle ? "切换 " : "换范围 ") + (index+1) + "/" + choices.length;
  cycle.onclick = () => pickRange(choices[(index+1) % choices.length]);
  if (brush && !$("selection-marks")) {
    const layer = document.createElement("div");
    layer.id = "selection-marks";
    layer.setAttribute("aria-hidden", "true");
    $("board-pieces").append(layer);
  }
  if (stroke?.active) paint(stroke.cells, true);
  else if (current.group && current.hover && !count) paint(alternatives(current.hover)[0] || [], true);
  else showValues();
  place(tools, panel);
}

function beginStroke(event) {
  if (!event.isPrimary) {
    cancelStroke();
    return;
  }
  if (!current?.brush || event.button !== 0) return;
  // The hover preview snaps grid gaps to the nearest square. Let the same
  // mouse gesture start there without the stage capturing it for a pan.
  const gap = event.pointerType !== "touch" && current.brush.shapes && event.target === $("board");
  if (!gap && !aimedPoint(event)) return;
  const start = boardPoint(event);
  if (!start) return;
  if (gap) event.stopPropagation();
  const brush = current.brush;
  const inside = current.group && brush.shapes.shifted && brush.values.some(p => sameCell(p, start.cell));
  stroke = {pointer:event.pointerId, x:event.clientX, y:event.clientY, start:start.cell, last:start.cell,
    grabbed:inside ? brush.values : null, values:brush.values.slice(), cells:[], active:false};
}

function trace(event) {
  if (!stroke || stroke.pointer !== event.pointerId || !current?.brush) return;
  const hit = boardPoint(event);
  if (!hit) {
    if (stroke.active && stroke.grabbed) {
      stroke.last = null;
      stroke.cells = stroke.values = [];
      paint([], true);
    }
    return;
  }
  const brush = current.brush;
  if (!stroke.active) {
    if (Math.hypot(event.clientX - stroke.x, event.clientY - stroke.y) < 10) return;
    stroke.active = true;
    current.hover = null;
    $("selection-tools").classList.add("is-tracing");
    if (!current.group) extendStroke(brush, stroke.values, stroke.start);
  }
  if (current.group) {
    const pick = stroke.grabbed ? brush.shapes.shifted?.(stroke.grabbed, stroke.start, hit.cell)
      : alternatives(hit, stroke.start)[0];
    stroke.cells = stroke.values = pick || [];
  } else {
    for (const p of strokeCells(stroke.last, hit.cell)) {
      const accepted = extendStroke(brush, stroke.values, p);
      if (brush.origin) stroke.invalid = accepted ? null : stroke.invalid || p;
    }
    stroke.cells = brushCells(brush, stroke.values);
  }
  stroke.last = hit.cell;
  paint(stroke.cells, true);
  if (!current.group) $("selection-note").textContent = progress(brush, stroke.values.length, stroke.values)
    + (stroke.invalid ? " · " + pathRejectReason(brush, stroke.values, stroke.invalid) : "");
}

function cancelStroke() {
  const active = stroke?.active;
  stroke = null;
  if (active) {
    $("selection-tools").classList.remove("is-tracing");
    renderSelectionTools();
  }
}

function finishStroke(event) {
  if (!stroke || stroke.pointer !== event.pointerId) return;
  trace(event);
  const drag = stroke;
  stroke = null;
  if (!drag.active) return;
  $("selection-tools").classList.remove("is-tracing");
  ui.boardDragSuppressUntil = Date.now() + 160;
  if (!current?.brush || !canInteract() || identity(selectedAction()) !== current.key) {
    renderSelectionTools();
    return;
  }
  if (!boardPoint(event)) {
    renderSelectionTools();
    if (current?.brush?.origin) explainInvalidBoardChoice(drag.last, "已拖出棋盘，本次未选中");
    return;
  }
  if (current.group && !drag.values.length) {
    renderSelectionTools();
    explainInvalidBoardChoice(drag.last, "此范围不可选");
    return;
  }
  // Shift the direction pad's pivot with the area, even if another corner
  // was used as the handle. A drag from outside still picks a fresh area.
  if (drag.grabbed && current.cell) {
    current.cell = {x:current.cell.x + drag.last.x - drag.start.x, y:current.cell.y + drag.last.y - drag.start.y};
  } else {
    // Keep the first square under the pointer as the pivot for a drawn
    // line. Otherwise its arrows would reverse as soon as the player lets go.
    current.cell = current.group && current.brush.shapes.line && drag.values.some(c => sameCell(c, drag.start))
      ? drag.start : drag.last;
  }
  current.panel = false;
  const rejection = drag.invalid && pathRejectReason(current.brush, drag.values, drag.invalid);
  current.brush.apply(drag.values);
  recentTouchStroke = event.pointerType === "touch" ? {key:current.key, until:Date.now()+500} : null;
  refresh();
  if (rejection) explainInvalidBoardChoice(drag.invalid, rejection);
}

// One short cue in stage coordinates. No unit lookup or inferred collision:
// a failed selection must never give away an unseen occupant.
let dismissInvalid;
export function explainInvalidBoardChoice(cell, text) {
  dismissInvalid?.();
  // Capture runs before the normal board handler. A rejected click must
  // leave confirmation at the last accepted step, including after a poll.
  if (current?.previousAim) {
    current.cell = current.previousAim.cell;
    current.panel = current.previousAim.panel;
    current.previousAim = null;
  }
  const stage = $("board-stage");
  const anchor = square(cell)?.getBoundingClientRect();
  if (!stage || !anchor?.width || !stage.clientWidth) return;
  const view = stage.getBoundingClientRect();
  const marker = document.createElement("div");
  marker.className = "board-invalid";
  marker.setAttribute("role", "status");
  Object.assign(marker.style, {
    left: anchor.left - view.left - stage.clientLeft + "px", top: anchor.top - view.top - stage.clientTop + "px",
    width: anchor.width + "px", height: anchor.height + "px",
  });
  const label = document.createElement("span");
  label.style.maxWidth = Math.max(1, stage.clientWidth - 12) + "px";
  marker.append(label);
  stage.append(marker);
  label.textContent = text;
  const obstacles = [];
  for (const id of ["selection-tools", "attack-preview", "board-alert", "action-wheel", "battle-right-rail"]) {
    const node = $(id);
    if (node?.offsetWidth) obstacles.push({rect:node.getBoundingClientRect(), strong:true});
  }
  const pos = selectionPosition(view, anchor, label.offsetWidth, label.offsetHeight, obstacles, 8);
  label.style.left = Math.round(pos.left - anchor.left) + "px";
  label.style.top = Math.round(pos.top - anchor.top) + "px";
  const events = new AbortController();
  const clear = () => {
    clearTimeout(timer);
    events.abort();
    marker.remove();
    dismissInvalid = null;
  };
  const timer = setTimeout(clear, 1450);
  dismissInvalid = clear;
  for (const type of ["pointerdown", "keydown", "wheel", "resize"]) {
    window.addEventListener(type, clear, {capture:true, passive:true, signal:events.signal});
  }
}

export function undoSelectionStep() {
  if (stroke) {
    cancelStroke();
    ui.boardDragSuppressUntil = Date.now() + 160;
    return true;
  }
  if (!current?.brush || !canInteract() || identity(selectedAction()) !== current.key) return false;
  const brush = current.brush;
  if (!brush.values.length) {
    if (!brush.unitPath) return false;
    setStagedUnitPathTargetId(null);
    refresh();
    return true;
  }
  const values = current.group ? [] : brush.values.slice(0,-1);
  current.cell = brushCells(brush, values).at(-1) || null;
  current.hover = null;
  brush.apply(values);
  refresh();
  return true;
}

// A browser can suppress the first synthetic click immediately after a
// touch drag. Only accept a fresh, stationary tap on the same confirmation
// button for that selection. Lifting the original drag must never commit.
function bindPostDragTap(button) {
  let tap;
  button.addEventListener("touchstart", event => {
    const stroke = recentTouchStroke;
    recentTouchStroke = null;
    tap = !button.disabled && event.touches.length===1 && stroke && stroke.until>=Date.now()
      && current?.key===stroke.key ? {key:stroke.key, start:event.touches[0]} : null;
  }, {passive:true});
  button.addEventListener("touchcancel", () => {tap=null;});
  button.addEventListener("touchmove", event => {
    if (!tap) return;
    const t=event.touches[0];
    if (event.touches.length!==1 || Math.hypot(t.clientX-tap.start.clientX,t.clientY-tap.start.clientY)>9) tap=null;
  }, {passive:true});
  button.addEventListener("touchend", event => {
    const press=tap;
    tap=null;
    if (!press || !event.cancelable || event.touches.length || button.disabled || current?.key!==press.key) return;
    const end=event.changedTouches[0];
    if (end.identifier!==press.start.identifier || !button.contains(document.elementFromPoint(end.clientX,end.clientY))) return;
    event.preventDefault();
    button.click();
  }, {passive:false});
}

export function bindSelectionTools(render) {
  bindPostDragTap($("complete-targeting"));
  refresh = render;
  const world = $("board-world");
  $("selection-mode").onclick = () => {
    if (!current) return;
    current.manual = !current.manual;
    current.hover = null;
    renderSelectionTools();
  };
  $("selection-undo").onclick = undoSelectionStep;
  $("board-alert").addEventListener("click", event => {
    if (current && event.target.closest("button")) current.panel = true;
  }, true);
  world.addEventListener("click", event => {
    if (!current || !canInteract() || Date.now() < ui.boardDragSuppressUntil) return;
    const cell = aimedPoint(event);
    if (!cell) return;
    if (!current.group) {
      // The large-unit pad calls cell.click() on behalf of its own button.
      // Keep its built-in confirmation when the pad initiated the step.
      if (!event.detail && current.panel && $("board-alert").classList.contains("large-move-panel")) return;
      current.previousAim = {cell:current.cell, panel:current.panel};
      current.cell = cell;
      current.panel = false;
      return; // Keep the standard click handlers for all other selections.
    }
    event.stopPropagation();
    const hit = event.detail ? boardPoint(event) : {cell};
    const pick = hit && alternatives(hit)[0];
    if (!pick) {
      if (hit) explainInvalidBoardChoice(hit.cell, "此范围不可选");
      return;
    }
    current.panel = false;
    current.cell = hit.cell;
    current.brush.apply(pick);
    refresh();
  }, true);
  world.addEventListener("pointerdown", beginStroke, true);
  document.addEventListener("pointermove", trace, true);
  document.addEventListener("pointerup", finishStroke, true);
  document.addEventListener("pointercancel", cancelStroke, true);
  window.addEventListener("blur", cancelStroke);
  world.addEventListener("pointermove", event => {
    if (event.pointerType === "mouse" && current?.brush?.moveRoutes && !stroke) {
      const point = aimedPoint(event);
      const route = point && current.brush.moveRoutes.get(positionKey(point));
      if (route) paint(route.path, true);
      else showValues();
      return;
    }
    if (event.pointerType === "touch" || !current?.group || stroke || current.brush.values.length) return;
    const hit = boardPoint(event);
    current.hover = hit;
    paint(hit && alternatives(hit)[0] || [], true);
  });
  world.addEventListener("pointerleave", () => {
    if ((current?.group || current?.brush?.moveRoutes) && !stroke) {
      current.hover = null;
      showValues();
    }
  });
}
