import { unitTip, placeTrainingTip } from './training-hints.js';
import { syncAdviceTimer } from './hero-advice.js';
// Inspection only. No targeting classes, action payloads or turn state are changed.
import { $ } from "../core/dom.js";
import { attachmentLinks, bundleFor, unitOccupiedCells, viewerTeamId } from "../core/net.js";
import { state } from "../core/state.js";
import { resolutionGroups } from "./chain-order.js";
import { battleTeamLabel } from "./teams.js";
import { trimNumber } from "./vfx.js";
import { peekSources, scrollSourceText } from './unit-sources.js';
import { pointStrip, pointTotals, visibleEffects } from "./unit-points.js";

function el(tag, cls, text) {
  const node = document.createElement(tag);
  node.className = cls;
  if (text != null) node.textContent = text;
  return node;
}

function orderText(index) {
  if (index < 0) return "";
  if (index === 0) return "当前行动";
  return index === 1 ? "下一位" : "后续第 " + index + " 位";
}

function reactionText(reaction, pending) {
  const data = reaction.payload || reaction;
  const name = reaction.display_name || data.action_name || "响应";
  // Use the public effect clause, without repeating cost/trigger metadata.
  const description = data.description || reaction.description || "";
  const effect = data.action_code === "shield_bash" ? description.split("；").at(-1) : description;
  return [name + (pending ? "已选 · 待结算" : " · 预选中"), effect];
}

function isRecipient(action, id) {
  return (action?.reaction_target_unit_ids ?? action?.target_unit_ids ?? []).includes(id);
}

function situation(unit, visible, effects) {
  const chain = state.battle.pending_chain;
  const current = state.battle.control_handoff_unit_id || state.battle.active_turn_unit_id;
  const actions = bundleFor(unit.id)?.actions;
  const own = unit.player_id === viewerTeamId();
  const chosen = chain?.chosen_reactions?.find(entry => entry.actor_id === unit.id);
  if (chosen) return reactionText(chosen, true);
  if (chain?.current_unit_id === unit.id) {
    const preview = state.selectedUnitId === unit.id && bundleFor(unit.id)?.reactions?.actions?.find(
      action => action.action_code === state.selectedActionCode);
    if (preview) return reactionText(preview, false);
    return ["正在响应", isRecipient(chain.queued_action, unit.id) ? "本段受影响" : ""];
  }
  const origin = chain?.queued_action;
  if (origin?.actor_id === unit.id) return ["发起 · " + (origin.display_name || "原行动"), "等待连锁结算"];
  if (isRecipient(origin, unit.id)) return ["本段受影响", chain.pending_reactor_ids?.includes(unit.id) ? "等待响应" : "等待连锁结算"];
  if (chain?.pending_reactor_ids?.includes(unit.id)) return ["等待响应"];
  const guard = effects.find(effect => effect.name === "盾击护身");
  if (guard) return [guard.name + " · 生效中", guard.description];
  if (own && current === unit.id && actions && !chain) {
    const move = actions.actions?.find(entry => entry.kind === "move");
    const steps = move?.preview?.selection?.max_steps;
    const left = actions.attacks_left;
    const parts = [];
    if (actions.can_move === false) parts.push("不可移动");
    else if (actions.can_move && Number.isFinite(steps)) parts.push("移动最多 " + steps + " 格");
    if (unit.cannot_attack) parts.push("不可普攻");
    else if (Number.isFinite(left)) parts.push("普攻剩 " + left + " 次");
    if (parts.length) return [parts.join(" · ")];
  }
  // A reaction event alone is not proof of a block. Require the public
  // receipt for the last use and never attribute a name-only log to a twin.
  const events = state.battle.visual_events || [];
  const last = events.findLast(event => event.actor_id === unit.id || event.target_unit_ids?.includes(unit.id));
  if (last && !chain && events.some(event => event.actor_id === unit.id && event.action_code === "shield_bash")
      && visible.filter(other => other.name === unit.name).length === 1) {
    const group = resolutionGroups(events).get(last);
    if (group?.some(event => event.actor_id === unit.id && event.action_code === "shield_bash")) {
      const logs = state.battle.logs || [];
      const start = logs.lastIndexOf(unit.name + " 连锁使用【盾击】。");
      if (start >= 0 && logs.includes(unit.name + " 的盾击挡下下一次伤害。", start)) {
        return ["盾击已挡下一次伤害"];
      }
    }
  }
  return [];
}

function metric(label, value, cls = "") {
  const node = el("span", cls, label);
  node.append(el("b", "", value));
  return node;
}

function paintCard(card, unit, visible, index, ranges) {
  const seat = state.room?.seats?.find(s => s.player_id === unit.owner_seat_id);
  const owner = [battleTeamLabel(unit.player_id), seat?.name,
    unit.owner_seat_id ? "席位 " + unit.owner_seat_id : ""].filter(Boolean);
  const head = el("div", "peek-head");
  head.append(el("strong", "", unit.name), el("span", "", orderText(index)));
  const nodes = [head, el("div", "peek-owner", owner.join(" · "))];
  const links = attachmentLinks(unit, visible);
  if (links.length) nodes.push(el("div", "peek-note", links.map(link => link.role + " · " + link.name).join("　")));
  const original = state.battle.pending_chain?.queued_action;
  const source = original && visible.find(other => other.id === original.actor_id);
  if (source && isRecipient(original, unit.id)) {
    nodes.push(el("div", "peek-detail", source.name + " 对其使用" + (original.display_name || "原行动")));
  }
  const effects = visibleEffects(unit);
  const [title, detail] = situation(unit, visible, effects);
  if (title) nodes.push(el("div", "peek-note", title));
  if (detail) nodes.push(el("div", "peek-detail", detail));
  const stats = unit.stats || {};
  const maxMana = unit.max_mana ?? stats.max_mana ?? unit.base_stats?.mana;
  const number = n => n == null ? "–" : trimNumber(n);
  const resources = el("div", "peek-values");
  resources.append(metric("血", number(unit.hp) + " / " + number(unit.max_hp), "peek-hp"),
    metric("魔", number(unit.mana) + " / " + (unit.unbounded_mana ? "∞" : number(maxMana)), "peek-mp"));
  const attributes = el("div", "peek-values");
  attributes.append(metric("攻", number(stats.attack)), metric("守", number(stats.defense)),
    metric("速", number(stats.speed)), metric("范", number(stats.attack_range)));
  nodes.push(resources, attributes);
  const points = pointTotals(effects);
  if (points.length) nodes.push(pointStrip(points));
  const protection = [];
  if (unit.total_shields > 0) protection.push("护盾 " + number(unit.total_shields));
  if (unit.dodge_charges > 0) protection.push("闪避 " + number(unit.dodge_charges));
  if (unit.physical_immunity && unit.magic_immunity) protection.push("无敌");
  else if (unit.physical_immunity) protection.push("物免");
  else if (unit.magic_immunity) protection.push("魔免");
  if (unit.cannot_be_targeted) protection.push("不可选中");
  if (protection.length) nodes.push(el("div", "peek-defense", protection.join(" · ")));
  const statuses = effects.filter(effect => !effect.counter && effect.name && !title?.includes(effect.name))
    .map(effect => effect.name + (effect.count > 1 ? " ×" + effect.count : ""));
  if (statuses.length) nodes.push(el("div", "peek-status", statuses.join(" · ")));
  if (ranges) {
    const key = el("div", "peek-key", "基础范围");
    if (ranges.move) key.append(el("span", "peek-key-move", "移动"));
    if (ranges.attack) key.append(el("span", "peek-key-attack", "普攻"));
    nodes.push(key);
  }
  const sources = peekSources(unit);
  if (sources) nodes.push(sources);
  card.replaceChildren(...nodes);
  placeTrainingTip(card,unitTip(unit,links,points),sources || null);
  card.dataset.viewKey = "";
  card.classList.add("tactical-peek");
  card.classList.remove("is-empty");
}

// Public geometric reference only. No pathfinding, secret occupancies or
// guess at variant-specific attacks. Use every occupied cell of a large body.
function basicRanges(unit) {
  const battle = state.battle;
  if (state.selectedActionCode || state.hoveredActionCode || state.aiPreview || battle.pending_chain ||
      battle.pending_damage_choice || battle.pending_respawn || battle.winner) return null;
  const actor = battle.control_handoff_unit_id || battle.active_turn_unit_id;
  const current = actor === unit.id ? bundleFor(unit.id)?.actions : null;
  const steps = current?.actions?.find(entry => entry.kind === "move")?.preview?.selection?.max_steps;
  const move = !unit.cannot_move && !unit.cannot_normal_move && current?.can_move !== false
    && Math.floor(steps ?? unit.stats?.speed);
  const attack = !unit.cannot_attack && current?.attacks_left !== 0 && Math.floor(unit.stats?.attack_range);
  return move > 0 || attack > 0 ? { move, attack } : null;
}

function paintRange(unit, ranges) {
  const origins = unitOccupiedCells(unit);
  for (const cell of $("board").querySelectorAll(".cell")) {
    const x = Number(cell.dataset.x);
    const y = Number(cell.dataset.y);
    let move = false, attack = false;
    for (const pos of origins) {
      const dx = Math.abs(x - pos.x);
      const dy = Math.abs(y - pos.y);
      const distance = Math.max(dx, dy);
      if (!distance) { move = attack = false; break; }
      if (distance <= ranges.move) move = true;
      if (distance <= ranges.attack && (!dx || !dy || dx === dy)) attack = true;
    }
    if (move) cell.classList.add("peek-move");
    if (attack) cell.classList.add("peek-attack");
  }
}

function paintOrder(world, turns, focused, visible) {
  const board = world.getBoundingClientRect();
  if (!board.width || !board.height) return;
  const pieces = new Map(Array.from(world.querySelectorAll(".board-piece[data-unit-id]"), p => [p.dataset.unitId, p]));
  const rings = new Map();
  for (const unit of visible) {
    const rect = pieces.get(unit.id)?.querySelector(".piece-ring")?.getBoundingClientRect();
    if (rect?.width) rings.set(unit.id, rect);
  }
  const blocked = [...rings.values()];
  for (const mark of document.querySelectorAll(".chain-badge,.unit-mark-group,.mount-health-badge,.battle-loss,.battle-action-cue")) {
    if (mark.offsetWidth !== 0) blocked.push(mark.getBoundingClientRect());
  }
  const layer = el("div", "peek-order");
  layer.setAttribute("aria-hidden", "true");
  layer.style.setProperty("--peek-scale", world.offsetWidth / board.width);
  const entries = new Map();
  turns.forEach(({unitId}, index) => {
    if (rings.has(unitId) && !entries.has(unitId)) entries.set(unitId, index);
  });
  for (const [id, index] of entries) {
    const r = rings.get(id);
    const x = r.left + r.width / 2;
    const y = r.top + r.height / 2;
    const w = index === 0 ? 36 : index > 9 ? 32 : 26;
    const positions = [[x, r.top-18], [x, r.bottom+18], [r.right+w/2+6, y], [r.left-w/2-6, y]];
    for (const [cx, cy] of positions) {
      const rect = { left:cx-w/2, right:cx+w/2, top:cy-10, bottom:cy+10 };
      if (rect.left < board.left || rect.right > board.right || rect.top < board.top || rect.bottom > board.bottom) continue;
      if (blocked.some(b => rect.left < b.right+2 && rect.right > b.left-2 &&
        rect.top < b.bottom+2 && rect.bottom > b.top-2)) continue;
      const label = el("span", index === 0 ? "peek-now" : id === focused ? "peek-focus" : "", index ? "+" + index : "当前");
      label.style.left = (cx-board.left) * 100 / board.width + "%";
      label.style.top = (cy-board.top) * 100 / board.height + "%";
      layer.append(label);
      blocked.push(rect);
      break;
    }
  }
  pieces.get(focused)?.classList.add("peek-unit");
  world.append(layer);
}

let lastView;
let leaveTimer;

// Let a pointer cross the empty space from a unit or turn badge to the text.
// A different unit, an action, or a hidden source always takes precedence.
export function retainTacticalPeek() {
  if (!lastView || state.screen !== "battle" || state.selectedActionCode || state.aiPreview) return false;
  const card = $("hover-card");
  if (!card?.classList.contains("peek-readable")) return false;
  const unit = lastView[0];
  if (!state.battle?.units?.some(u => u.id === unit.id && u.position && !u.banished && u.alive !== false)) return false;
  if (card.matches(":hover")) return true;
  if (!leaveTimer) {
    // Firefox dispatches pointerleave before the next element matches :hover.
    // Let the new hit target settle before checking the canvas.
    leaveTimer = setTimeout(() => {
      leaveTimer = null;
      if (!card.matches(":hover")) clearTacticalPeek();
    }, 350);
    requestAnimationFrame(() => {
      if (leaveTimer && !card.offsetParent?.matches(":hover")) clearTacticalPeek();
    });
  }
  return true;
}

function cancelPeekLeave() {
  if (leaveTimer) clearTimeout(leaveTimer);
  leaveTimer = null;
}

// A card can linger while the pointer crosses an empty square. Give the
// wheel to the card only while still pointing at the inspected unit.
export function scrollBoardPeek(event) {
  const unit = lastView?.[0];
  if (!unit || state.screen !== "battle" || state.hoveredUnitId !== unit.id
      || state.selectedActionCode || state.aiPreview) return false;
  const hit = event.target?.closest?.("#board .cell, #board-pieces .board-piece");
  if (!hit) return false;
  const {unitId, x, y} = hit.dataset;
  // A rider can share the mount's square but has its own pointer target.
  const onUnit = unitId ? unitId === unit.id
    : unitOccupiedCells(unit).some(p => p.x === Number(x) && p.y === Number(y));
  return onUnit && scrollTacticalPeek(event);
}

export function scrollTacticalPeek(event) {
  return !!lastView && scrollSourceText($("hover-card").querySelector(".peek-sources"), event);
}

export function clearTacticalPeek() {
  if (!lastView) return;
  cancelPeekLeave();
  lastView = null;
  const world = $("board-world");
  world?.querySelector(".peek-order")?.remove();
  for (const item of world?.querySelectorAll(".peek-unit,.peek-move,.peek-attack") || []) {
    item.classList.remove("peek-unit", "peek-move", "peek-attack");
  }
  const card = $("hover-card");
  if (!card?.classList.contains("tactical-peek")) return;
  card.classList.remove("tactical-peek", "peek-readable", "peek-compact", "peek-aiming", "peek-below");
  syncAdviceTimer();
  card.onpointerleave = null;
  card.onwheel = null;
  for (const prop of ["--peek-top","--peek-left","--peek-max"]) card.style.removeProperty(prop);
  if (!card.querySelector(".peek-head")) return; // A skill may have replaced us first.
  card.replaceChildren();
  card.classList.add("is-empty");
}

export function renderTacticalPeek(unit, turns = [], rangesOnly = false) {
  const card = $("hover-card"), world = $("board-world");
  const visible = (state.battle?.units || []).filter(u => u.position && !u.banished && u.alive !== false);
  const shown = visible.find(u => u.id === unit?.id);
  if (!shown || !card || !world || state.screen !== "battle") return clearTacticalPeek();
  cancelPeekLeave();
  // Pointer movement inside a single square should not trigger layout work.
  const view = [shown, state.battle, state.selectedActionCode, state.hoveredActionCode, state.aiPreview,
    $("board").firstElementChild, world.querySelector(".chain-board"), world.style.transform,
    turns.map(t => t.unitId).join("|"), state.hoveredUnitId, rangesOnly];
  if (lastView && view.every((value, i) => value === lastView[i])) return;
  const scroll = lastView?.[0]?.id === shown.id ? card.querySelector(".peek-sources")?.scrollTop : 0;
  clearTacticalPeek();
  lastView = view;
  const ranges = basicRanges(shown);
  if (ranges) paintRange(shown, ranges);
  paintOrder(world, turns, shown.id, visible);
  if (rangesOnly) {
    card.classList.add("is-empty");
    card.replaceChildren();
    return;
  }
  paintCard(card, shown, visible, turns.findIndex(turn => turn.unitId === shown.id), ranges);
  syncAdviceTimer();
  const canvas = card.offsetParent?.getBoundingClientRect();
  if (!canvas) return;
  const stage = $("board-stage").getBoundingClientRect();
  const ring = world.querySelector(".peek-unit .piece-ring")?.getBoundingClientRect();
  const margin = stage.width < 700 ? 6 : 12;
  const top = stage.top + margin;
  const surrender = $("surrender-battle")?.getBoundingClientRect();
  const bottom = Math.min(stage.bottom, surrender?.width ? surrender.top : stage.bottom) - margin;
  const height = bottom - top;
  if (height < 340) card.classList.add("peek-compact");
  // During targeting the board owns the wheel. Keep the non-scrollable
  // summary short on narrow stages, leaving the full inspection card on idle.
  if (state.selectedActionCode && state.hoveredUnitId === shown.id && stage.width < 1000) {
    card.classList.add("peek-aiming");
  }
  card.style.setProperty("--peek-max", Math.max(120, height) + "px");
  card.style.setProperty("--peek-top", top - canvas.top + "px");
  const bounds = card.getBoundingClientRect();
  const wheel = $("action-wheel")?.getBoundingClientRect();
  const tools = $("selection-tools")?.getBoundingClientRect();
  const left = stage.left + margin;
  const right = Math.max(left, stage.right - margin - bounds.width);
  // Keep the existing dialogue in place. Stack below it when there is
  // room, otherwise use the other side or shorten the scrollable area.
  const advice = $("turn-advice")?.getBoundingClientRect();
  const across = (x, box) => box?.width && box.left < x + bounds.width + 6 && box.right + 6 > x;
  const columns = [left, right].map(x => {
    let start = top;
    let end = bottom;
    if (across(x, advice)) {
      if (advice.top - top < bottom - advice.bottom) start = advice.bottom + 10;
      else end = advice.top - 10;
    }
    return {x, start, end, size:Math.min(bounds.height, Math.max(0, end - start))};
  });
  const spots = [...columns.map(c => ({...c, y:c.start})), ...columns.map(c => ({...c, y:c.end - c.size}))]
    .sort((a,b) => b.size - a.size);
  const covers = ({x,y,size}, box) => across(x, box) && box.top < y + size + 8 && box.bottom + 8 > y;
  const safe = spots.filter(spot => !covers(spot, ring));
  const clearOfTools = safe.filter(spot => !covers(spot, tools));
  const spot = clearOfTools.find(spot => !covers(spot, wheel)) || clearOfTools[0] || safe[0] || spots[0];
  const {x, y} = spot;
  if (!safe.length && ring.top - y > 180) {
    card.style.setProperty("--peek-max", ring.top - y - 8 + "px");
  } else if (spot.size < bounds.height) {
    card.style.setProperty("--peek-max", spot.size + "px");
  }
  if (y > top) card.classList.add("peek-below");
  card.style.setProperty("--peek-top", y - canvas.top + "px");
  card.style.setProperty("--peek-left", x - canvas.left + "px");
  const sources = card.querySelector(".peek-sources");
  if (sources) {
    if (sources.scrollHeight > sources.clientHeight + 1) {
      const onBoard = !state.selectedActionCode && !state.aiPreview && window.matchMedia?.("(any-hover: hover)").matches;
      const cue = el("small", "peek-more", onBoard ? "鼠标留在武将上，滚动查看 ↓" : "滚动查看 ↓");
      card.append(cue);
      // Restore only after reserving space for the cue. Restoring before
      // layout clamps the last few pixels on each room refresh.
      sources.scrollTop = scroll || 0;
      const sync = () => { cue.hidden = sources.scrollTop + sources.clientHeight >= sources.scrollHeight - 1; };
      sources.onscroll = sync;
      sync();
    }
    const clipped = card.getBoundingClientRect();
    const blocksUnit = ring && ring.left < clipped.right && ring.right > clipped.left
      && ring.top < clipped.bottom && ring.bottom > clipped.top;
    if (!blocksUnit && !state.selectedActionCode && !state.aiPreview) {
      card.classList.add("peek-readable");
      card.onwheel = scrollTacticalPeek;
      card.onpointerleave = () => clearTacticalPeek();
    }
  }
}
