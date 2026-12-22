// The same pad presents staged skill choices and immediate resolution prompts.
// Preserve each protocol's original option and event handler.
import { $ } from '../core/dom.js';
import { canInteract, selectedUnit, unitById, unitOccupiedCells } from '../core/net.js';
import { state } from '../core/state.js';
import { compass, choiceHeading } from './compass.js';
import { placeBoardPanel } from './board-panel.js';
import { displayActions, selectedAction } from './vfx.js';
import { actionTitle, cellDirectionOptions, directionArea, growthPlan, optionEntries, skillPaymentPending, skillPaymentOnly,
  stagedBodyCells, stagedBodyDirection, stagedCellDirection, stagedCellDirectionCell, stagedCellDirectionCode,
  stagedDirectionOnly, stagedMultiDirection, stagedMultiTargetIds, stagedOptionCode,
  stagedPatternChoiceCode, stagedUnitDirection, stagedUnitDirectionTargetId } from './targeting.js';

function center(unit) {
  const cells = unitOccupiedCells(unit);
  if (!cells.length) return unit?.position;
  const mean = key => Math.round(cells.reduce((n, p) => n + p[key], 0) / cells.length);
  return {x: mean("x"), y: mean("y")};
}

function selectionModel(action, prompt) {
  if (prompt) {
    if (!["required_direction", "required_option_selection"].includes(prompt.kind)) return null;
    const actions = displayActions();
    if (!actions.length || !actions.every(a => a.heading)) return null;
    return {title:prompt.action_name || "选择方向", origins:[], immediate:true,
      entries:actions, hint:"点选方向立即生效"};
  }
  const selection = action?.preview?.selection;
  if (!selection || skillPaymentPending(action) || skillPaymentOnly(action)) return null;
  const model = {title: actionTitle(action), entries: selection.directions, origins:[center(selectedUnit())],
    hint:selection.prompt || "选择方向后完成选择"};
  switch (selection.mode) {
    case "direction_only":
      return {...model, field:"direction-only", selected:stagedDirectionOnly(action)};
    case "unit_direction": {
      const target = unitById(stagedUnitDirectionTargetId(action));
      return {...model, field:"unit-direction", selected:stagedUnitDirection(action),
        origins:[center(target)], hint:target ? "目标 · " + target.name : "请选择目标和方向"};
    }
    case "body_direction": {
      const cells = stagedBodyCells(action);
      return {...model, field:"direction", selected:stagedBodyDirection(action), origins:cells,
        hint:cells.length ? "已选身体格 · " + cells.length : "请选择身体格和方向"};
    }
    case "multi_unit": {
      const ids = stagedMultiTargetIds(action);
      if (!selection.directions?.length) return null;
      return {...model, field:"multi-direction", selected:stagedMultiDirection(action),
        origins:ids.map(id => center(unitById(id))), hint:selection.prompt || "已选目标 · " + ids.length};
    }
    case "cell_direction": {
      const cell = stagedCellDirectionCell(action);
      const entries = cell ? cellDirectionOptions(action, cell) : [];
      return {...model, field:"cell-direction", entries, origins:[cell],
        selected:stagedCellDirectionCode(action) || stagedCellDirection(action),
        hint:!cell ? "点击棋盘上的蓝框" : entries.length ? "以落点为起点" : "此处没有可选方向，请更换落点",
        area:entry => directionArea(action, cell, entry)};
    }
    case "option": {
      const growth = growthPlan(action);
      if (growth) {
        const tied = growth.tied.map(c => c.heading.name);
        return {...model, field:"option", selected:stagedOptionCode(action), origins:[], growth,
          entries:selection.options, area:entry => selection.cells_by_option[entry.code],
          hint:tied.length ? "此格可选" + tied.join("或") : "点棋盘上的箭头或选择方向"};
      }
      return {...model, field:"option", selected:stagedOptionCode(action),
        entries:optionEntries(action)};
    }
    case "choice_pattern":
      if (selection.allocation) return null;
      return {...model, field:"pattern", entries:selection.choices, selected:stagedPatternChoiceCode(action),
        hint:action.kind === "attack" ? "选好方向后点击高亮目标" : selection.cell_prompt || "选择方向后点击高亮格",
        area:entry => (action.preview.pattern_destinations || []).filter(d => d.choice_code === entry.code)
          .flatMap(d => d.destination_cells || [])};
    default: return null;
  }
}

function marker(root, cell, type) {
  const node = document.createElement("i");
  node.className = type;
  node.style.gridColumn = String(cell.x + 1);
  node.style.gridRow = String(cell.y + 1);
  root.append(node);
  return node;
}

function setChoice(button, model, entry, selectPrompt) {
  if (model.immediate) {
    button.onclick = () => selectPrompt(entry);
  } else if (entry.code != null) {
    const field = model.field === "pattern" ? "pattern-choice" : model.field + "-code";
    button.setAttribute("data-" + field, entry.code);
  } else {
    button.setAttribute("data-" + model.field + "-dx", entry.dx);
    button.setAttribute("data-" + model.field + "-dy", entry.dy);
  }
}

function selectedEntry(entry, value) {
  if (!value) return false;
  return entry.code != null ? entry.code === value :
    Number(entry.dx) === value.dx && Number(entry.dy) === value.dy;
}

export function renderDirectionPicker(extraButtons, selectPrompt) {
  if (!canInteract()) return false;
  const prompt = state.battle.pending_damage_choice;
  const action = prompt ? null : selectedAction();
  const model = selectionModel(action, prompt);
  if (!model?.entries || (!model.entries.length && model.field !== "cell-direction")) return false;
  const choices = model.entries.map(entry => ({entry, heading:entry.heading || choiceHeading(entry)}));
  if (choices.some(choice => !choice.heading)) return false;
  const slots = compass.map(d => d && choices.filter(choice => choice.heading.index === d.index));
  // A salvo has a second, independent choice. Other non-unique labels may
  // have distinct effects and must stay in the ordinary option list.
  if (slots.some(group => group?.length > 1 && group.some(c => !c.heading.shots))) return false;
  const selected = choices.find(c => selectedEntry(c.entry, model.selected));
  const panel = $("board-alert");
  const board = $("board");
  const pieces = $("board-pieces");
  const origins = model.origins.filter(Boolean);
  const growth = model.growth;
  const awaitingLanding = model.field === "cell-direction" && !origins.length;
  // Before a pick use the caster. Then follow the last chosen target, body
  // square or landing. Resolution prompts belong to the unit being asked.
  const anchor = origins.at(-1) || (prompt?.unit_id && center(unitById(prompt.unit_id))) || center(selectedUnit());
  const square = anchor && board.querySelector(`[data-x="${anchor.x}"][data-y="${anchor.y}"]`);
  const extra = extraButtons(action, model.field);
  const key = JSON.stringify([model.title, model.field, model.hint, origins, model.selected, extra,
    prompt?.prompt_id, choices.map(c => [c.heading.index, c.entry.code, c.entry.disabled, c.entry.target_unit_id])]);
  const reuse = panel.classList.contains("direction-picker") && panel.dataset.pickerKey === key;
  const previous = reuse ? panel.querySelector("[data-heading].is-peeking")?.dataset.heading : null;
  if (!reuse) {
    panel.dataset.pickerKey = key;
    panel.className = "board-alert direction-picker";
    panel.classList.toggle("is-immediate", Boolean(model.immediate));
    panel.innerHTML = `
      <div class="direction-info">
        <strong></strong>
        <div class="direction-value" role="status"></div>
        <div class="direction-hint"></div>
      </div>
      <div class="direction-grid" role="group" aria-label="选择方向"></div>
      <div class="direction-extras">${extra}</div>`;
    panel.querySelector("strong").textContent = model.title;
  }
  const grid = panel.querySelector(".direction-grid");
  const readout = panel.querySelector(".direction-value");
  const hint = panel.querySelector(".direction-hint");
  const extras = panel.querySelector(".direction-extras");
  const layer = document.createElement("div");
  layer.className = "direction-layer";
  layer.classList.toggle("is-growth", Boolean(growth));
  layer.setAttribute("aria-hidden", "true");
  pieces.querySelector(".direction-layer")?.remove();
  pieces.append(layer);

  function paint(peek) {
    const current = peek || selected;
    const heading = current?.heading;
    readout.textContent = heading ? (peek && peek !== selected ? "预览 · " : "") + heading.arrow + " 向" + heading.name
      + (heading.shots ? " · " + heading.shots + " 发" : "") : awaitingLanding ? "选择落点" : "选择方向";
    for (const btn of grid.querySelectorAll("[data-heading]")) {
      btn.classList.toggle("is-peeking", Boolean(peek && Number(btn.dataset.heading) === heading.index));
    }
    layer.replaceChildren();
    for (const cell of origins) {
      const pin = marker(layer, cell, "direction-source");
      if (heading) {
        pin.classList.add("has-heading");
        pin.style.setProperty("--angle", Math.atan2(heading.dy, heading.dx) + "rad");
      }
    }
    const area = current && (model.area?.(current.entry) || current.entry.preview?.cells);
    if (growth) {
      const size = Math.sqrt((area?.length || 0) + unitOccupiedCells(selectedUnit()).length);
      hint.textContent = area?.length ? "扩至 " + size + "×" + size + "，新增" + area.length + "格" : model.hint;
      for (const c of growth.choices) {
        const arrow = marker(layer, c.corner, "growth-arrow");
        const glyph = document.createElement("b");
        glyph.textContent = c.heading.arrow;
        arrow.append(glyph);
        arrow.classList.toggle("is-lit", current ? c.code === current.entry.code : growth.tied.includes(c));
      }
    } else {
      hint.textContent = area?.length && model.field === "cell-direction" ? "橙框为攻击范围" : model.hint;
    }
    for (const cell of area || []) marker(layer, cell, "direction-hit");
  }

  function previewOnHover(node, choice) {
    node.onpointerenter = event => { if (!node.disabled && (!event.pointerType || event.pointerType === "mouse")) paint(choice); };
    node.onpointerleave = node.onblur = () => paint(null);
    node.onfocus = () => { if (node.matches(":focus-visible")) paint(choice); };
  }

  let peek = null;
  for (let i = 0; i < slots.length; i++) {
    const group = slots[i];
    const slot = reuse ? grid.children[i] : document.createElement(group?.length ? "button" : "span");
    if (!reuse) grid.append(slot);
    if (!group?.length) {
      slot.setAttribute("aria-hidden", "true");
      slot.textContent = i === 4 ? "方向" : awaitingLanding ? compass[i].arrow : "";
      slot.classList.toggle("is-waiting", awaitingLanding && i !== 4);
      continue;
    }
    const current = group.find(c => c.heading.shots === selected?.heading.shots) || group[0];
    if (previous === String(i)) peek = current;
    const {entry, heading} = current;
    if (!reuse) {
      slot.type = "button";
      slot.className = "board-alert-choice";
      slot.dataset.heading = String(i);
      slot.innerHTML = `<b aria-hidden="true">${heading.arrow}</b><small>${heading.name}</small>`;
      slot.setAttribute("aria-label", "向" + heading.name);
      slot.classList.toggle("is-candidate", Boolean(growth?.tied.some(c => c.code === entry.code)));
      slot.disabled = Boolean(entry.disabled);
      if (!model.immediate) slot.setAttribute("aria-pressed", String(selected === current));
    }
    setChoice(slot, model, entry, selectPrompt);
    previewOnHover(slot, current);
  }
  if (growth) {
    for (const cell of board.querySelectorAll(".is-growth-option")) {
      const options = growth.cells.get(cell.dataset.x + "," + cell.dataset.y)?.choices;
      if (options?.length === 1) previewOnHover(cell, choices.find(c => c.entry.code === options[0].code));
    }
  }
  if (!reuse && selected?.heading.shots) {
    for (const choice of slots[selected.heading.index]) {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "board-alert-choice";
      button.textContent = choice.heading.shots + " 发";
      button.setAttribute("aria-pressed", String(choice === selected));
      setChoice(button, model, choice.entry);
      extras.append(button);
    }
  }
  paint(peek);
  const reserved = choices.flatMap(({entry}) => model.area?.(entry) || entry.preview?.cells || []);
  placeBoardPanel(panel, board, square, reserved);
  return true;
}
