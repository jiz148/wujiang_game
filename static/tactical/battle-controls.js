import { $ } from '../core/dom.js';
import { state } from '../core/state.js';
import { canInteract, isChainMode, isDamageChoiceMode, isRespawnMode } from '../core/net.js';
import { hasCancelableTargetSelection } from './targeting.js';
import { clearActionSelection } from './session.js';
import { undoSelectionStep } from './selection-tools.js';

// Opening the wheel is strictly local. Only choosing a different action
// hands control back to onActionClick and its usual targeting/submit rules.
let switching = "";
let held = null;
function selectionKey() {
  return JSON.stringify([state.room?.room_id, state.room?.match_id, state.room?.input_version,
    state.battle?.turn_number, state.battle?.pending_chain?.current_unit_id,
    state.selectedUnitId, state.selectedActionCode, state.effectSourceChoiceId]);
}

// Replacing a pressed button on an unchanged poll drops the browser's click.
// Keep its real DOM node only while this exact input is still legal.
export function holdingBoardChoice() {
  if (!held) return false;
  if (state.screen !== "battle" || !canInteract() || selectionKey() !== held.key ||
      state.stagedPayload !== held.draft || !held.target.isConnected) held = null;
  return Boolean(held);
}

export function updateActionSwitch(targeting, actions) {
  const button = $("switch-action");
  if (!button) return false;
  button.hidden = !targeting || state.screen !== "battle" || isChainMode() || isDamageChoiceMode()
    || isRespawnMode() || !canInteract() || !actions.some(a => a.code !== state.selectedActionCode);
  if (button.hidden || switching !== selectionKey()) switching = "";
  button.setAttribute("aria-expanded", String(Boolean(switching)));
  return Boolean(switching);
}

export function closeActionSwitch() {
  if (!switching) return false;
  switching = "";
  state.hoveredActionCode = "";
  return true;
}

// For compound prompts, undo one dependent choice before its prerequisite.
// Brush-backed cells and paths are handled by the existing undo control.
export function previousTargetStep(draft) {
  if (!draft) return undefined;
  const next = {...draft};
  if (next.unitCellsTargetId) delete next.unitCellsTargetId;
  else if (next.placements?.length) next.placements = next.placements.slice(0,-1);
  else if (next.ravenIds?.length) next.ravenIds = next.ravenIds.slice(0,-1);
  else if (next.path?.length) next.path = next.path.slice(0,-1);
  else if (next.cells?.length) next.cells = next.cells.slice(0,-1);
  else {
    const key = ["chainTarget", "cellDirectionCode", "direction", "growthCell", "optionCode",
      "cell", "targetUnitId", "retreatCell", "reviveUnitId", "unitPathTargetId",
      "crowTargetId", "choiceCode", "attackVariant", "statName", "paymentCode"].find(k => next[k]);
    if (!key) return undefined;
    delete next[key];
  }
  return Object.values(next).some(v => Array.isArray(v) ? v.length : v) ? next : null;
}

function undoTarget(render) {
  if (closeActionSwitch()) return render();
  if (undoSelectionStep()) return;
  const next = previousTargetStep(state.stagedPayload);
  if (next !== undefined) state.stagedPayload = next;
  else clearActionSelection();
  render();
}

export function bindBattleControls(render) {
  const stage = $("board-stage");
  const swap = $("switch-action");
  swap.addEventListener("click", event => {
    if (swap.hidden || !hasCancelableTargetSelection()) return;
    if (!closeActionSwitch()) switching = selectionKey();
    render();
    if (switching && !event.detail) {
      $("action-wheel").querySelector("button:enabled:not(.is-selected)")?.focus({preventScroll:true});
    }
  });
  stage.addEventListener("contextmenu", event => {
    if (event.button !== 2 || event.pointerType === "touch" || event.altKey || event.shiftKey ||
        state.screen !== "battle" || !hasCancelableTargetSelection() ||
        event.target.closest("input,textarea,select,.game-over-overlay")) return;
    event.preventDefault();
    event.stopPropagation();
    undoTarget(render);
    globalThis.WujiangBattleFeedback?.tap?.();
  }, true);
  document.addEventListener("keydown", event => {
    if (state.screen !== "battle" || event.isComposing || event.defaultPrevented || event.ctrlKey ||
        event.altKey || event.metaKey || event.target.closest?.("input,textarea,select,[contenteditable=true]") ||
        document.querySelector(".modal-open,.dialog-overlay,.menu.is-open,[role=dialog]:not(.hidden,[hidden])")) return;
    if (event.key === "Escape" && closeActionSwitch()) {
      event.preventDefault();
      render();
      swap.focus({preventScroll:true});
    } else if (event.key.toLowerCase() === "q" && !swap.hidden && swap.offsetWidth) {
      event.preventDefault();
      if (!event.repeat) swap.click();
    }
  }, true);
  // Dismissal by clicking the board must never cast the old skill.
  stage.addEventListener("click", event => {
    if (!switching || event.target.closest("#switch-action,#action-wheel")) return;
    if (event.target.closest("#board-world")) {
      event.preventDefault();
      event.stopPropagation();
    }
    closeActionSwitch();
    render();
  }, true);
  stage.addEventListener("pointerdown", event => {
    if (switching && event.target.closest("#board-world")) {
      event.stopPropagation();
      return;
    }
    if (event.isPrimary && event.button === 0 && state.room?.input_version && canInteract() &&
        event.target.closest("#board-world :is(.cell,.board-piece)")) {
      held = {pointer:event.pointerId, target:event.target, key:selectionKey(), draft:state.stagedPayload};
    }
  }, true);
  function release(event) {
    if (held?.pointer === event.pointerId) held = null;
  }
  window.addEventListener("pointerup", release, true);
  window.addEventListener("pointercancel", release, true);
  window.addEventListener("blur", () => { held = null; });
  document.addEventListener("click", event => {
    const btn = event.target.closest?.("button:enabled");
    if (!btn || state.screen !== "battle" || !btn.closest("#action-wheel,#selection-tools,#board-alert,.battle-dock__tabs,#action-panel,#chain-response,.battle-hud") ||
        btn.closest(".cell")) return;
    globalThis.WujiangBattleFeedback?.tap?.(btn.matches("#complete-targeting,.large-move-confirm,.cr-confirm"));
  }, true);
}
