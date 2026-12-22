// Battle-room session bookkeeping and polling.
import { $ } from '../core/dom.js';
import { showConnectionNotice } from '../core/connection.js';
import { ensureSelectedUnit } from '../core/events.js';
import { activeBundles, allUnits, currentRespawnPrompt, isChainMode, isDamageChoiceMode, isGameOver, isRespawnMode, roomNameKey, roomQueryId, roomTokenKey, syncLocation, unitById } from '../core/net.js';
import { state, ui } from '../core/state.js';
import { syncScreen } from '../core/ui.js';

export function loadStoredIdentity(roomId) {
  if (!roomId) return { token: "", name: "" };
  const tokenKey = roomTokenKey(roomId);
  const nameKey = roomNameKey(roomId);
  return {
    token: localStorage.getItem(tokenKey) || sessionStorage.getItem(tokenKey) || "",
    name: localStorage.getItem(nameKey) || sessionStorage.getItem(nameKey) || "",
  };
}

export function clearStoredIdentity(roomId) {
  if (!roomId) return;
  const tokenKey = roomTokenKey(roomId);
  const nameKey = roomNameKey(roomId);
  sessionStorage.removeItem(tokenKey);
  sessionStorage.removeItem(nameKey);
  localStorage.removeItem(tokenKey);
  localStorage.removeItem(nameKey);
}

export function clearRoomView() {
  if (state.connectionLostAt || state.battleSubmitting || state.battleRetry) showConnectionNotice();
  ui.lastLobbyRenderSignature = "";
  ui.lastHomeRenderSignature = "";
  ui.roomRequestEpoch += 1;
  ui.pollBackoffMs = ui.nextRoomPollAt = 0;
  state.playerToken = "";
  state.room = null;
  state.battle = null;
  state.liveBattle = null;
  state.connectionLostAt = 0;
  state.reconnectedAt = 0;
  state.battleSubmitting = false;
  state.battleSubmission = "";
  state.battleRetry = null;
  state.lobbySubmitting = false;
  state.reconcilingAction = false;
  state.replayMode = false;
  state.replayStepIndex = 0;
  state.replayOmniscient = false;
  state.roomError = "";
  state.roomForm.joinRoomCode = "";
  state.selectedUnitId = "";
  state.inspectedUnitId = "";
  clearActionSelection();
}

// 离开视图不放弃席位。再次打开邀请或从列表返回时，仍能恢复原身份。
export function leaveRoomView() {
  clearRoomView();
  syncLocation(state.screen, "");
}

export function resetRoomSession({ rooms = state.rooms, roomId = roomQueryId() } = {}) {
  clearStoredIdentity(roomId);
  clearRoomView();
  state.rooms = rooms || [];
  syncLocation("draft", "");
  syncScreen({ preferBattle: false });
}

export function saveStoredIdentity(roomId, token, name) {
  if (!roomId || !token) return;
  const tokenKey = roomTokenKey(roomId);
  const nameKey = roomNameKey(roomId);
  sessionStorage.setItem(tokenKey, token);
  localStorage.setItem(tokenKey, token);
  if (name) {
    sessionStorage.setItem(nameKey, name);
    localStorage.setItem(nameKey, name);
  }
}

export function syncIdentityFromUrl() {
  const roomId = roomQueryId();
  if (roomId && state.room && state.room.room_id !== roomId) clearRoomView();
  if (!roomId || state.playerToken) return;
  const identity = loadStoredIdentity(roomId);
  if (identity.token) {
    state.playerToken = identity.token;
  }
}

export function ensureDraftSelection() {
  return;
}

// Many public prompts have no prompt_id and reuse positional button codes.
// A new question can therefore have the same actor and "required_option_0".
export function pendingChoiceKey() {
  const prompt = state.battle?.pending_damage_choice;
  if (!prompt) return "";
  const room = state.room;
  return JSON.stringify([room?.room_id, room?.match_id, room?.viewer_player_id, room?.input_version,
    Boolean(room?.viewer_ai_takeover), Boolean(state.replayMode), state.battle.input_player, prompt]);
}

export function syncSelectedUnitAfterStateChange(previousChoice = "") {
  // A stationary pointer won't re-enter an unchanged button after a poll.
  // Drop the old selection on entry, replacement or exit, not on each snapshot.
  if (previousChoice !== pendingChoiceKey()) clearActionSelection();
  if (!state.battle) {
    state.selectedUnitId = "";
    state.inspectedUnitId = "";
    return;
  }
  if (state.inspectedUnitId && !unitById(state.inspectedUnitId)) {
    state.inspectedUnitId = "";
  }
  if (isRespawnMode()) {
    state.selectedUnitId = currentRespawnPrompt()?.unit_id || "";
    return;
  }
  if (isDamageChoiceMode()) {
    state.selectedUnitId = state.battle.pending_damage_choice.unit_id;
    return;
  }
  if (isChainMode()) {
    state.selectedUnitId = state.battle.pending_chain?.current_unit_id || "";
    return;
  }
  if (isGameOver()) {
    if (!unitById(state.selectedUnitId)) {
      state.selectedUnitId = allUnits()[0]?.id || "";
    }
    return;
  }
  const controllable = activeBundles().map((entry) => entry.unit_id);
  if (!controllable.length) {
    ensureSelectedUnit();
    return;
  }
  if (!unitById(state.selectedUnitId) || !controllable.includes(state.selectedUnitId)) {
    state.selectedUnitId = controllable[0] || allUnits()[0]?.id || "";
  }
}

export function clearActionSelection() {
  // A keyboard or long-press inspection has no mouse leave to dismiss it.
  if (!state.hoverPointer) state.hoveredUnitId = "";
  state.selectedActionCode = "";
  state.selectedActionSnapshot = null;
  state.mimicChoice = null;
  state.hoveredActionCode = "";
  state.stagedPayload = null;
  state.effectSourceChoiceId = "";
}

// 这里原本在启动时把二十来个按钮和段落的文案重写一遍，而每一条 index.html
// 里都已经写过。结果是改文案要改两处，且 JS 那份总会覆盖标记——新加的按钮
// 文案会莫名其妙地被改回旧词。文案归标记所有，这里只保留标记表达不了的部分。
export function hydrateStaticLabels() {
  document.title = "\u6b66\u5c06";
}
