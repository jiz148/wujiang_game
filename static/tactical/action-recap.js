import { $ } from '../core/dom.js';
import { state } from '../core/state.js';
import { viewerTeamId } from '../core/net.js';
import { describeCombatAction } from './combat-cues.js';

// Only use coordinates recorded in this viewer's public event. A target
// may already have moved, become hidden, died, or been replaced by a summon.
export function recentActions(battle, side) {
  const board = battle?.board;
  if (!board) return [];
  const inside = p => Number.isInteger(p?.x) && Number.isInteger(p?.y)
    && p.x >= 0 && p.y >= 0 && p.x < board.width && p.y < board.height;
  const items = [];
  for (const event of [...(battle.visual_events || [])].reverse()) {
    const source = inside(event.source_cell) ? event.source_cell : null;
    const cells = (event.target_cells || []).filter(inside);
    if ((!source && !cells.length) || event.id == null) continue;
    const info = describeCombatAction(event, battle, side);
    items.push({id:String(event.id), source, cells, kind:event.kind, text:info.text});
    if (items.length === 3) break;
  }
  return items;
}

let recapRecords = [];
let activeRecap = null;
let recapTimer;
let recapMatch = "";

function clearRecap() {
  clearTimeout(recapTimer);
  activeRecap = null;
  $("board-world")?.querySelector(".action-recap")?.remove();
  $("recent-actions")?.querySelector("[aria-pressed=true]")?.setAttribute("aria-pressed","false");
}

function showRecap(id, origin) {
  const item = recapRecords.find(row => row.id === id);
  const board = $("board");
  const world = $("board-world");
  if (!item || !board || !world || state.screen !== "battle" || state.battle?.pending_chain) return;
  if (activeRecap?.id === id && activeRecap.origin === origin && world.querySelector(".action-recap")) return;
  clearRecap();
  activeRecap = {id, origin};
  const layer = document.createElement("div");
  layer.className = "action-recap";
  layer.setAttribute("aria-hidden","true");
  layer.style.gridTemplateColumns = board.style.gridTemplateColumns;
  layer.style.gridTemplateRows = board.style.gridTemplateRows;
  const marks = new Map();
  function mark(p, role) {
    const key = p.x + "," + p.y;
    if (!marks.has(key)) {
      const node = document.createElement("i");
      node.style.gridColumn = String(p.x + 1);
      node.style.gridRow = String(p.y + 1);
      marks.set(key,node);
      layer.append(node);
    }
    const square = marks.get(key);
    square.classList.add(role);
    return square;
  }
  if (item.source) mark(item.source,"from").textContent = item.kind === "move" ? "起点" : "来源";
  item.cells.forEach((p,i) => {
    const square = mark(p,"to");
    if (square.classList.contains("from")) square.textContent = "原格";
    else if (i === 0) square.textContent = item.kind === "move" ? "落点" : item.cells.length > 1 ? "范围" : "目标";
  });
  world.append(layer);
  const row = Array.from($("recent-actions").children).find(btn => btn.dataset.eventId === id);
  row?.setAttribute("aria-pressed","true");
  if (origin === "press") recapTimer = setTimeout(clearRecap, 3200);
}

export function renderActionRecap() {
  const list = $("recent-actions");
  if (!list) return;
  const key = JSON.stringify([state.room?.room_id,state.room?.match_id,state.room?.viewer_player_id,
    state.screen,state.replayMode,Boolean(state.battle?.pending_chain)]);
  const items = state.screen === "battle" ? recentActions(state.battle,viewerTeamId()) : [];
  const signature = JSON.stringify(items);
  if (key === recapMatch && list.dataset.recap === signature) return;
  recapMatch = key;
  clearRecap();
  recapRecords = items;
  list.dataset.recap = signature;
  list.replaceChildren();
  list.hidden = !items.length || Boolean(state.battle?.pending_chain);
  if (list.hidden) return;
  for (const item of items) {
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.eventId = item.id;
    button.textContent = item.text;
    button.setAttribute("aria-pressed","false");
    button.title = "在棋盘上回看当时的位置";
    button.onpointerenter = event => {
      if (event.pointerType !== "touch") showRecap(item.id,"list");
    };
    button.onpointerleave = () => { if (activeRecap?.origin === "list") clearRecap(); };
    button.onfocus = () => { if (button.matches(":focus-visible")) showRecap(item.id,"list"); };
    button.onblur = () => { if (activeRecap?.origin === "list") clearRecap(); };
    button.onclick = () => {
      if (window.matchMedia("(max-width:1179px)").matches) $("toggle-right-rail").click();
      showRecap(item.id,"press");
    };
    list.append(button);
  }
}

export function bindActionRecap() {
  const canvas = $("board-stage").closest(".battle-canvas");
  // The bottom caption remains click-through even over the last board row.
  canvas.addEventListener("pointermove", event => {
    if (event.pointerType === "touch" || event.buttons || activeRecap?.origin === "press") return;
    const label = $("combat-feedback-feed")?.firstElementChild;
    if (label?.dataset.eventId && !state.selectedActionCode && !state.battle?.pending_chain &&
        !event.target.closest("button:not(.cell),.battle-dock") && event.clientY >= canvas.getBoundingClientRect().bottom - 180) {
      const r = label.getBoundingClientRect();
      if (event.clientX >= r.left && event.clientX <= r.right && event.clientY >= r.top &&
          event.clientY <= r.bottom && getComputedStyle(label).visibility === "visible") {
        showRecap(label.dataset.eventId,"feed");
        return;
      }
    }
    if (activeRecap?.origin === "feed") clearRecap();
  }, {passive:true});
  canvas.addEventListener("pointerleave", clearRecap);
  document.addEventListener("pointerdown", () => { if (activeRecap) clearRecap(); }, true);
  document.addEventListener("keydown", () => { if (activeRecap) clearRecap(); }, true);
  window.addEventListener("blur", clearRecap);
}
