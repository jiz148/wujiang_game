// The projected body and route share the board grid. Both the pad and
// destination clicks use the same reference cell and stage engine anchors.
import { $ } from '../core/dom.js';
import { state } from '../core/state.js';
import { unitById, unitFootprintCellsAt, unitOccupiedCells, unitsAtCell } from '../core/net.js';
import { positionKey, positionsToSet, selectedAction } from './vfx.js';
import { positionUnitStatuses } from './unit-status.js';
import { placeBoardPanel } from './board-panel.js';
import { compass } from './compass.js';

const directions = compass.map(d => d?.name || "");
const symbols = compass.map(d => d?.arrow || "");
const direction = (dx, dy) => (dy + 1) * 3 + dx + 1;
const angle = (dx, dy) => Math.atan2(dy, dx) + "rad";

function mark(layer, type, point) {
  const node = document.createElement("i");
  node.className = "move-" + type;
  node.style.gridColumn = String(point.x + 1);
  node.style.gridRow = String(point.y + 1);
  layer.append(node);
  return node;
}

function frame(layer, cells, type) {
  const xs = cells.map(p => p.x);
  const ys = cells.map(p => p.y);
  const x = Math.min(...xs);
  const y = Math.min(...ys);
  const width = Math.max(...xs) - x + 1;
  const height = Math.max(...ys) - y + 1;
  // Do not include the empty part of an irregular body inside the outline.
  if (width * height !== cells.length) {
    for (const cell of cells) mark(layer, type, cell);
    return;
  }
  const outline = mark(layer, type, {x, y});
  outline.style.gridColumnEnd = "span " + width;
  outline.style.gridRowEnd = "span " + height;
}

export function showLargeMove(plan, board, pieces, cells, width, undo) {
  const {unit, origin, head, steps, chosen, aim, max} = plan;
  const panel = $("board-alert");
  const piece = [...pieces.querySelectorAll(".board-piece")].find(node => node.dataset.unitId === unit.id);
  if (!panel || !piece) return null;
  const at = p => cells[p.y * width + p.x];
  const original = unitFootprintCellsAt(unit, origin);
  const originalKeys = positionsToSet(original);
  const riders = [];
  for (const node of pieces.querySelectorAll(".is-mounted-rider")) {
    const rider = unitById(node.dataset.unitId);
    if (rider?.mounted_on_unit_id === unit.id && rider.position) {
      riders.push({node, cells: unitOccupiedCells(rider)});
    }
  }
  const badge = [...pieces.querySelectorAll(".mount-health-badge")].find(node => node.dataset.unitId === unit.id);
  const layer = document.createElement("div");
  layer.className = "large-move-layer";
  layer.setAttribute("aria-hidden", "true");
  pieces.append(layer);
  board.classList.add("is-large-move");
  piece.classList.add("is-move-token");
  const colors = getComputedStyle(piece);
  board.style.setProperty("--move-fill", colors.getPropertyValue("--piece-fill-1"));
  board.style.setProperty("--move-highlight", colors.getPropertyValue("--piece-fill-2"));
  panel.style.setProperty("--move-highlight", colors.getPropertyValue("--piece-fill-2"));

  // Live room polling recreates the floor. Keep the controls and an in-progress
  // pointer gesture stable across snapshots, but not after adding/undoing a step.
  const key = JSON.stringify([unit.id, origin, chosen]);
  const reuse = panel.classList.contains("large-move-panel");
  const pointed = reuse && panel.dataset.moveKey === key
    ? panel.querySelector("button.is-pointed")?.dataset.step : null;
  panel.dataset.moveKey = key;
  panel.className = "board-alert large-move-panel";
  if (!reuse) panel.innerHTML = `
    <div class="large-move-info">
      <strong></strong><span class="large-move-readout" role="status"></span>
      <div class="large-move-path"></div>
      <div class="large-move-key"><span>腾空</span><span>仍占</span><span>新占</span></div>
    </div>
    <div class="large-move-pad" role="group" aria-label="逐步选择方向"></div>
    <div class="large-move-actions">
      <button type="button" class="large-move-undo">撤销一步</button>
      <button type="button" class="large-move-confirm">确认移动</button>
    </div>`;
  const pad = panel.querySelector(".large-move-pad");
  const readout = panel.querySelector(".large-move-readout");
  const pathText = panel.querySelector(".large-move-path");
  const title = panel.querySelector("strong");
  title.textContent = unit.name;
  title.title = unit.name;
  const back = panel.querySelector(".large-move-undo");
  const confirm = panel.querySelector(".large-move-confirm");
  back.disabled = !chosen.length;
  back.onclick = undo;
  confirm.disabled = !plan.canStop;
  confirm.onclick = () => $("complete-targeting").click();

  let hovering = null;
  let painted = [];
  function paint(next) {
    hovering = next;
    const dest = next?.anchor || head;
    const path = next?.path || (next ? [...chosen, dest] : chosen);
    const body = unitFootprintCellsAt(unit, dest);
    const keys = positionsToSet(body);
    const transit = path.length > 0 && !(next ? next.canStop : plan.canStop);
    for (const cell of painted) cell.classList.remove("is-move-free", "is-move-hold", "is-move-new");
    painted = [...body, ...original].map(at);
    for (const p of original) {
      at(p).classList.add(keys.has(positionKey(p)) ? "is-move-hold" : "is-move-free");
    }
    for (const p of body) if (!originalKeys.has(positionKey(p))) at(p).classList.add("is-move-new");
    layer.replaceChildren();
    layer.classList.toggle("is-previewing", Boolean(next));
    if (path.length) frame(layer, original, "origin");
    frame(layer, body, transit ? "transit" : "outline");
    // Show the same translation as the engine, without changing any unit
    // position or staging an additional move for the rider.
    const passengers = new Set();
    const shiftX = dest.x - origin.x;
    const shiftY = dest.y - origin.y;
    for (const {node, cells} of riders) {
      // Change only the start, preserving the span of a multi-cell rider.
      node.style.gridColumnStart = String(Number(node.dataset.x) + shiftX + 1);
      node.style.gridRowStart = String(Number(node.dataset.y) + shiftY + 1);
      for (const p of cells) passengers.add(positionKey({x:p.x + shiftX, y:p.y + shiftY}));
    }
    // On a pickup the passenger stays put. Keep the aim and the submitted
    // anchor stable, but draw the mount's name in a free part of its body.
    const stationary = p => unitsAtCell(p.x, p.y).filter(u =>
      u.id !== unit.id && u.mounted_on_unit_id !== unit.id && !u.standable_terrain);
    const occupied = p => passengers.has(positionKey(p)) || stationary(p).length > 0;
    const target = aim(dest);
    const point = occupied(target) ? body.find(p => !occupied(p)) || target : target;
    piece.style.gridColumn = String(point.x + 1);
    piece.style.gridRow = String(point.y + 1);
    if (badge) {
      badge.style.gridColumn = String(point.x + 1);
      badge.style.gridRow = String(point.y + 1);
    }
    piece.classList.toggle("is-crossing", occupied(point));
    const route = [origin, ...path].map(aim);
    if (state.room?.tutorial?.lesson_id) {
      mark(layer,"lesson-ref",route[0]).textContent="起点";
      if (path.length) mark(layer,"lesson-ref",target).textContent="终点";
    }
    const arrows = [];
    for (let i = 1; i < route.length; i++) {
      const from = route[i - 1];
      const to = route[i];
      const dx = to.x - from.x;
      const dy = to.y - from.y;
      arrows.push(symbols[direction(dx, dy)]);
      const line = mark(layer, "segment", from);
      line.style.setProperty("--heading", angle(dx, dy));
      if (dx && dy) line.classList.add("is-diagonal");
      if (occupied(from)) line.classList.add("skip-start");
      if (occupied(to)) line.classList.add("skip-end");
      if (next && i > chosen.length) line.classList.add("is-next");
    }
    if (path.length) mark(layer, "source", route[0]);
    if (!next) {
      for (const step of steps) {
        const arrow = mark(layer, "arrow", step.point);
        arrow.style.setProperty("--heading", angle(step.dx, step.dy));
        if (!step.canStop) arrow.classList.add("is-transit");
        if (passengers.has(positionKey(step.point)) || route.some(p => p.x === step.point.x && p.y === step.point.y)
            || unitsAtCell(step.point.x, step.point.y).some(u => u.id !== unit.id)) {
          arrow.classList.add("is-offset");
        }
      }
    }
    for (const button of pad.querySelectorAll("button")) {
      button.classList.toggle("is-pointed", Boolean(next && steps.includes(next) && button.dataset.step === next.dx + "," + next.dy));
    }
    const last = path.length ? route.at(-1) : null;
    const before = route.at(-2);
    const label = last ? "向" + directions[direction(last.x - before.x, last.y - before.y)]
      : plan.routes?.size ? "点终点寻路或按箭头" : "选择方向";
    panel.classList.toggle("is-transit", transit);
    const boarding = path.length && !transit && unit.is_mount
      ? new Set(body.flatMap(stationary).filter(u => u.player_id === unit.player_id).map(u => u.id)).size : 0;
    const hint = boarding ? " · 接上" + boarding + "人" : "";
    const auto = next && !steps.includes(next);
    readout.textContent = transit ? "仅可经过，不能停留" : (auto ? "寻路 · 共" + path.length + "步"
      : (next ? "预览 · " : chosen.length ? "已选 · " : "") + label) + hint;
    const cost = next?.cost ?? plan.spent ?? path.length;
    pathText.textContent = cost + " / " + max + (cost === path.length ? " 步  " : " 移动力  ")
      + (arrows.length > 5 ? "…" : "") + arrows.slice(-5).join("");
    positionUnitStatuses();
  }

  function bindPreview(node, step) {
    // A stationary pointer after a click must not preview a second step.
    const clear = () => { if (hovering === step) paint(null); };
    node.onpointermove = event => {
      if (event.pointerType === "mouse" && hovering !== step) paint(step);
    };
    node.onpointerleave = clear;
    node.onfocus = () => { if (node.matches(":focus-visible")) paint(step); };
    node.onblur = clear;
  }
  directions.forEach((name, i) => {
    if (!name) {
      if (!reuse) {
        const icon = document.createElement("span");
        icon.textContent = "移动";
        pad.append(icon);
      }
      return;
    }
    const dx = i % 3 - 1;
    const dy = Math.floor(i / 3) - 1;
    const step = steps.find(item => item.dx === dx && item.dy === dy);
    const button = reuse ? pad.children[i] : document.createElement("button");
    button.type = "button";
    button.dataset.step = dx + "," + dy;
    button.textContent = symbols[i];
    button.disabled = !step;
    const label = "向" + name + "一格" + (step && !step.canStop ? "，仅可经过" : "");
    button.setAttribute("aria-label", label);
    if (!reuse) pad.append(button);
    button.classList.toggle("is-transit", Boolean(step && !step.canStop));
    if (!step) {
      button.onpointermove = button.onpointerleave = button.onblur = button.onfocus = button.onclick = null;
      return;
    }
    const cell = at(step.point);
    cell.setAttribute("aria-label", label + "，" + cell.getAttribute("aria-label"));
    bindPreview(cell, step);
    bindPreview(button, step);
    button.onclick = () => cell.click();
  });
  if (plan.routes) for (const route of plan.routes.values()) bindPreview(at(route.point), route);
  paint(steps.find(step => pointed === step.dx + "," + step.dy) || null);
  // Protect the original destinations, even after part of the budget is spent.
  // The reference square can be offset from a multi-cell unit's engine anchor.
  const stops = (selectedAction()?.preview?.cells || []).map(aim);
  return () => placeBoardPanel(panel, board, at(aim(origin)), stops);
}
