// Room lifecycle calls: create, join, seats, ready and actions.
import { confirmDialog, openAppOverlay } from '../core/dialog.js';
import { chainKey } from './chain-order.js';
import { battleTeamLabel, roomLineupFormat, roomTeamIds } from './teams.js';
import { showConnectionNotice } from '../core/connection.js';
import { $ } from '../core/dom.js';
import { fallbackRoomModes } from '../core/events.js';
import { canInteract, fetchJson, hasBattle, hasRoom, isAiTakeover, isChainMode, isGameOver, isReplayMode, recordProductEvent, replayMeta, roomQueryId, syncLocation, unitsAtCell, viewerHasTurn, viewerPlayerId, viewerTeamId } from '../core/net.js';
import { refreshState, render } from '../core/render.js';
import { LAST_COMPLETED_MATCH_KEY, RECORDED_MATCH_ENDS_KEY, state, ui } from '../core/state.js';
import { courses, lessonRoomKey } from '../platform/academy-progress.js';
import { renderTraining } from './lesson-guide.js';
import { setScreen, syncScreen } from '../core/ui.js';
import { effectiveProfileName, openProfileModal, renderProfilePanel, requireAuthForRoomEntry } from '../platform/auth.js';
import { clearResumableTutorial } from '../platform/home.js';
import { roomStateLabel, syncAiPreview } from '../tactical/battle-ui.js';
import { clearActionSelection, clearRoomView, clearStoredIdentity, loadStoredIdentity, pendingChoiceKey, resetRoomSession, saveStoredIdentity, syncSelectedUnitAfterStateChange } from '../tactical/session.js';
import { actionNeedsTarget, controllerTypeLabel, currentPreview, currentRoomSeat, randomRoomRosterSize, roomSummaries, unitIsSelectableTarget } from '../tactical/targeting.js';
import { maxVisualEventId, positionKey, selectedAction, syncBattleVfxState, tutorialState, visualEvents, wrapCopiedActionPayload } from '../tactical/vfx.js';
import { describeCombatAction } from './combat-cues.js';
import { syncAdviceEvent } from './hero-advice.js';
import { adoptBattleLaunchFromRoom, currentBattleLaunch, exitBattle, rememberBattleLaunch } from '../bridge/battle-launch.js';
import { loadRecordedMatchEnds, syncStrategyCampaignFromRoomPayload } from '../bridge/campaign-battle.js';

function normalizePlayerNameForSeatMatch(name) {
  const cleaned = String(name || "").trim().split(/\s+/).filter(Boolean).join(" ");
  return (cleaned || "\u672a\u547d\u540d\u73a9\u5bb6").slice(0, 20);
}

function trackQuickAiMatchEnd() {
  const roomId = String(state.room?.room_id || "");
  if (!roomId || state.room?.experience_kind !== "quick_ai" || !state.battle?.winner || viewerTeamId() === null) return;
  const recorded = loadRecordedMatchEnds();
  const completedAt = Date.now();
  const completedMatch = {room_id: roomId, completed_at: completedAt, mode: "quick_ai"};
  state.lastCompletedMatch = completedMatch;
  localStorage.setItem(LAST_COMPLETED_MATCH_KEY, JSON.stringify(completedMatch));
  if (recorded.includes(roomId)) return;
  recorded.push(roomId);
  localStorage.setItem(RECORDED_MATCH_ENDS_KEY, JSON.stringify(recorded.slice(-40)));
  const createdAtMs = Number(state.room?.created_at || 0) * 1000;
  recordProductEvent("match_end", {
    match_id: roomId,
    mode: "quick_ai",
    result: Number(state.battle.winner) === Number(viewerTeamId()) ? "win" : "loss",
    duration_ms: createdAtMs > 0 ? Math.max(0, completedAt - createdAtMs) : 0,
  });
}

export function availableRoomModes() {
  return state.room?.available_modes?.length ? state.room.available_modes : fallbackRoomModes();
}

/**
 * 大厅上唯一的一行文字位，平时空着。
 *
 * 建房页原本挂着一整段随房间状态改写的解说；那些话玩家看一遍就够，却要一直占
 * 着屏幕。现在这行只在操作真的失败时才写字——它是报错的地方，不是介绍的地方。
 */
export function reportRoomError(message) {
  state.roomError = String(message || "");
  render();
}

export function storedIdentityForCurrentRoom() {
  return loadStoredIdentity(roomQueryId());
}

export function canReclaimSeatByName() {
  if (!roomQueryId() || !hasRoom() || viewerPlayerId() !== null || state.playerToken || !state.profileReady) {
    return false;
  }
  if (state.room.status === "lobby" && !state.room.is_full) {
    return false;
  }
  const currentName = normalizePlayerNameForSeatMatch(effectiveProfileName());
  return (state.room.seats || []).some((seat) => (
    seat.occupied && normalizePlayerNameForSeatMatch(seat.name) === currentName
  ));
}

function roomStateClass(room) {
  if (!room) return "";
  if (room.status === "battle") return "is-battle";
  if (room.is_full) return "is-full";
  return "";
}

export function shouldShowLobbyPanel() {
  if (!hasRoom() || !currentBattleLaunch().allowLobby) return false;
  return viewerPlayerId() !== null || state.room?.is_full || hasBattle();
}

export function applyRoomPayload(payload, { preserveScreen = false } = {}) {
  // 离开房间后，已经发出去的状态轮询还会带着旧房间回来。不拦下的话，
  // 人已经点了离开，界面却又被拉回那间房。
  if (state.suppressRoomId && String(payload?.room?.room_id || "") === state.suppressRoomId) return;
  const hadBattle = Boolean(state.liveBattle || state.battle);
  const previousScreen = state.screen;
  const previousBoardKey = state.battle ? `${state.battle.board.width}x${state.battle.board.height}` : "";
  const previousChessBoardKey = state.room?.mode === "autochess"
    ? `chess:${state.room.autochess?.config?.board_width || 0}x${state.room.autochess?.config?.board_height || 0}`
    : "";
  const previousRoomId = state.room?.room_id || "";
  const previousMatchId = String(state.room?.match_id || "");
  const previousChessPhase = state.room?.autochess?.phase || "";
  const previousBattle = state.liveBattle;
  const previousChoice = pendingChoiceKey();
  const previousViewer = state.room?.viewer_player_id;
  const wasReplay = state.replayMode;
  // 对局进行中，轮询带来的新棋盘会盖掉本地棋盘。
  // 一旦服务端把这场战斗拿掉，或本地已经钉住终局，就不再跟着切画面。
  const sameRoom = Boolean(previousRoomId && String(payload?.room?.room_id || "") === String(previousRoomId));
  const nextMatchId = String(payload?.room?.match_id || "");
  const nextFight = Boolean(payload?.battle && !payload.battle.winner && nextMatchId && nextMatchId !== previousMatchId);
  if (nextFight) state.holdBattleView = false;
  const keepLocalBattle = Boolean(
    previousScreen === "battle"
    && state.battle
    && !state.replayMode
    && sameRoom
    && !nextFight
    && (state.holdBattleView || !payload.battle)
  );
  const frozenBattle = keepLocalBattle ? state.battle : null;
  // 拿到了新的房间状态，说明上一条失败已经翻篇了。
  state.roomError = "";
  if (Array.isArray(payload.heroes)) state.heroes = payload.heroes;
  if (payload.rooms) {
    state.rooms = payload.rooms;
  }
  state.room = payload.room || null;
  state.historicalMatchId = state.room?.historical ? String(state.room.match_id || state.historicalMatchId || "") : "";
  state.lastTurnTimeoutAt = Math.max(
    state.lastTurnTimeoutAt,
    Number(state.room?.turn_timer?.last_timeout?.occurred_at || 0),
  );
  syncStrategyCampaignFromRoomPayload(payload);
  if (payload.strategy_campaign || payload.battle_recovery || state.room?.experience_kind === "strategy_campaign") {
    const launch = rememberBattleLaunch({
      ...(state.room?.launch_context || {}),
      source: "campaign",
      campaign_id: payload.strategy_campaign?.id,
    });
    if (state.room) state.room.launch_context = {
      source: launch.source,
      return_flow: launch.returnFlow,
      allow_lobby: launch.allowLobby,
      allow_rematch: launch.allowRematch,
      allow_roster_edit: launch.allowRosterEdit,
      campaign_id: launch.campaignId,
      battle_id: launch.battleId,
    };
    state.homeFlow = "campaign";
  } else {
    adoptBattleLaunchFromRoom(state.room);
  }
  state.liveBattle = payload.battle || null;
  if (frozenBattle) {
    state.battle = frozenBattle;
    state.liveBattle = frozenBattle;
    state.holdBattleView = true;
    if (state.room && state.settlementPostgame?.available) {
      state.room.postgame = state.settlementPostgame;
    }
  } else if (!state.replayMode || !state.liveBattle) {
    state.battle = state.liveBattle;
  }
  if (!state.room || state.room.room_id !== previousRoomId) {
    state.aiPreview = null;
    state.gameOverDismissed = false;
    state.holdBattleView = false;
    state.settlementPostgame = null;
    state.settlementSeats = null;
  }
  if (!state.room || state.room.room_id !== previousRoomId || !state.room.replay?.available) {
    state.replayMode = false;
    state.replayStepIndex = 0;
    state.replayOmniscient = false;
  }
  if (!state.room) {
    state.roomEditSeatId = null;
  } else {
    const editableSeatIds = new Set(
      (state.room.seats || [])
        .filter((seat) => seat.player_id === state.room.viewer_player_id || (state.room.viewer_is_host && seat.is_ai))
        .map((seat) => seat.player_id),
    );
    if (!editableSeatIds.has(Number(state.roomEditSeatId))) {
      state.roomEditSeatId = state.room.viewer_player_id || null;
    }
  }
  const nextBoardKey = state.battle ? `${state.battle.board.width}x${state.battle.board.height}` : "";
  const nextChessBoardKey = state.room?.mode === "autochess"
    ? `chess:${state.room.autochess?.config?.board_width || 0}x${state.room.autochess?.config?.board_height || 0}`
    : "";
  if (state.room?.mode === "autochess") {
    if (previousChessBoardKey && nextChessBoardKey !== previousChessBoardKey) {
      state.boardZoom = 1;
      state.boardPanX = 0;
      state.boardPanY = 0;
    }
  } else if (!state.battle || nextBoardKey !== previousBoardKey) {
    state.boardZoom = 1;
    state.boardPanX = 0;
    state.boardPanY = 0;
  }
  if (payload.player_token) {
    state.playerToken = payload.player_token;
  }
  if (state.room?.room_id && state.playerToken && state.room.viewer_player_id === null) {
    clearStoredIdentity(state.room.room_id);
    state.playerToken = "";
  }
  if (state.room?.room_id && state.playerToken) {
    saveStoredIdentity(
      state.room.room_id,
      state.playerToken,
      state.room.viewer_name || effectiveProfileName(),
    );
  }
  state.lastSyncAt = Date.now();
  const frameDelay = state.room?.simulation?.pending_action?.next_frame_ms;
  if (Number.isFinite(frameDelay) && !document.hidden && !state.replayMode && !state.connectionLostAt) {
    // A path can advance every 180 ms. Waiting a full normal poll per tile
    // makes long chases stall. No faster polling while players are deciding.
    ui.nextRoomPollAt = state.lastSyncAt + Math.max(200, Math.min(800, frameDelay));
  }
  const autoEnterBattle = Boolean(state.liveBattle)
    && Boolean(state.room?.viewer_player_id)
    && (!hadBattle || previousScreen === "battle");
  syncScreen({ preferBattle: autoEnterBattle || (preserveScreen && previousScreen === "battle") });
  if (state.screen === "battle" && state.battle?.winner && !state.replayMode) {
    state.holdBattleView = true;
    if (state.room?.postgame?.available) {
      state.settlementPostgame = JSON.parse(JSON.stringify(state.room.postgame));
    }
    if (!state.settlementSeats && state.room?.seats) {
      state.settlementSeats = state.room.seats.map((seat) => ({
        player_id: seat.player_id,
        team_id: seat.team_id,
        name: seat.name,
        is_ai: seat.is_ai,
        occupied: seat.occupied,
        team_name: seat.team_name,
      }));
    }
  }
  if (state.room?.mode === "autochess" && state.room.autochess?.phase !== "lobby" &&
      previousScreen === "draft" &&
      (previousRoomId !== state.room.room_id || previousChessPhase === "lobby")) {
    setScreen("autochess", { renderAfter: false });
  }
  if ((previousBattle?.pending_chain || state.battle?.pending_chain) &&
      (!sameRoom || previousViewer !== state.room?.viewer_player_id || nextFight ||
       chainKey(previousBattle) !== chainKey(state.battle) || state.room?.viewer_ai_takeover)) {
    clearActionSelection();
  }
  syncSelectedUnitAfterStateChange(previousChoice);
  const sameBattle = sameRoom && previousMatchId === nextMatchId && previousViewer === state.room?.viewer_player_id
    && nextBoardKey === previousBoardKey && !wasReplay;
  syncAdviceEvent(sameBattle ? previousBattle : null);
  if (!state.replayMode) syncBattleVfxState({ hadBattle, boardChanged: !sameBattle, previousBattle });
  const previousVisualEventId = maxVisualEventId(previousBattle?.visual_events || []);
  const feedbackEvents = previousBattle && sameBattle
    ? visualEvents().filter((event) => Number(event?.id || 0) > previousVisualEventId)
      .map(event => ({...event, caption:describeCombatAction(event, state.liveBattle, viewerTeamId()).text}))
    : [];
  globalThis.WujiangBattleFeedback?.consume({
    previousBattle: sameBattle ? previousBattle : null,
    battle: state.liveBattle,
    events: feedbackEvents,
    viewerTeamId: viewerTeamId(),
    replayMode: isReplayMode(),
    matchKey: `${state.room?.room_id || ""}:${state.room?.match_id || ""}`,
  });
  syncAiPreview(previousBattle, state.liveBattle);
  trackQuickAiMatchEnd();
}

export function roomModeMeta(modeCode = state.room?.mode) {
  return availableRoomModes().find((mode) => mode.code === modeCode) || fallbackRoomModes()[0];
}

export function isRandomRoomMode() {
  return state.room?.mode === "random";
}

export function openModePicker() {
  if (state.roomCreateBusy || state.roomJoinBusy) return;
  state.roomError = "";
  state.modePickerOpen = true;
  render();
  $("mode-classic")?.focus?.({ preventScroll: true });
}

export function closeModePicker() {
  if (state.roomCreateBusy) return;
  state.roomError = "";
  state.modePickerOpen = false;
  render();
  $("create-room")?.focus?.({ preventScroll: true });
}

export async function createRoom(mode = "classic") {
  if (state.roomCreateBusy || state.roomJoinBusy) return;
  if (!requireAuthForRoomEntry()) return;
  if (!state.profileReady) {
    openProfileModal();
    render();
    return;
  }
  const playerName = effectiveProfileName();
  state.roomForm.createName = playerName;
  state.suppressRoomId = "";
  state.roomCreateBusy = true;
  state.roomError = "";
  const selected = $(`mode-${mode}`);
  selected?.setAttribute("aria-busy", "true");
  render();
  try {
    const payload = await fetchJson("/api/rooms/create", {
      method: "POST",
      body: JSON.stringify({ player_name: playerName, mode }),
    });
    state.playerToken = payload.player_token;
    saveStoredIdentity(payload.room.room_id, payload.player_token, payload.room.viewer_name || playerName);
    state.modePickerOpen = false;
    syncLocation("draft", payload.room.room_id);
    applyRoomPayload(payload);
  } catch (error) {
    state.roomError = error.error || "创建房间失败，请重试。";
  } finally {
    state.roomCreateBusy = false;
    selected?.removeAttribute?.("aria-busy");
    render();
    if (state.modePickerOpen) selected?.focus?.({ preventScroll: true });
  }
}

export async function joinRoom(roomIdOverride = null) {
  if (state.roomJoinBusy || state.roomCreateBusy) return;
  state.suppressRoomId = "";
  if (!requireAuthForRoomEntry()) return;
  if (!state.profileReady) {
    openProfileModal();
    render();
    return;
  }
  const roomIdSource =
    typeof roomIdOverride === "string" ? roomIdOverride : $("join-room-code").value;
  const roomId = String(roomIdSource || "").trim().toUpperCase();
  if (!roomId) return;
  const playerName = effectiveProfileName();
  state.playerToken = "";
  state.roomForm.joinRoomCode = roomId;
  state.roomForm.joinName = playerName;
  ui.roomRequestEpoch += 1;
  state.roomJoinBusy = true;
  state.roomError = "";
  render();
  try {
    const payload = await fetchJson("/api/rooms/join", {
      method: "POST",
      timeoutMs: 12000,
      body: JSON.stringify({ room_id: roomId, player_name: playerName }),
    });
    state.playerToken = payload.player_token;
    saveStoredIdentity(payload.room.room_id, payload.player_token, payload.room.viewer_name || playerName);
    syncLocation("draft", payload.room.room_id);
    applyRoomPayload(payload);
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: false });
    }
    state.roomError = error.error || "加入房间失败，请检查房间码后重试。";
  } finally {
    state.roomJoinBusy = false;
    render();
  }
}

function openListedRoom(roomId) {
  state.suppressRoomId = "";
  state.playerToken = "";
  state.roomForm.joinRoomCode = roomId;
  $("join-room-code").value = roomId;
  syncLocation("draft", roomId);
  refreshState({ preserveScreen: false });
}

function joinListedRoom(roomId) {
  state.suppressRoomId = "";
  if (!state.profileReady) {
    openProfileModal();
    render();
    return;
  }
  state.playerToken = "";
  state.roomForm.joinRoomCode = roomId;
  $("join-room-code").value = roomId;
  joinRoom(roomId);
}

export function resumeStoredSeat(roomId = roomQueryId()) {
  state.suppressRoomId = "";
  const identity = loadStoredIdentity(roomId);
  if (!identity.token) {
    if (canReclaimSeatByName()) {
      joinRoom(roomId);
      return;
    }
    $("lobby-caption").textContent = "这个房间没有可继续的旧身份,请把昵称改回原来的玩家昵称后再尝试恢复。";
    return;
  }
  state.playerToken = identity.token;
  syncLocation("draft", roomId);
  refreshState({ preserveScreen: false }).then(() => {
    if (!viewerPlayerId()) {
      clearStoredIdentity(roomId);
      state.playerToken = "";
      $("lobby-caption").textContent = "之前保存的房间身份已经失效,请直接使用当前昵称重新加入。";
      render();
    }
  });
}

async function restartRoomDraft() {
  if (!hasRoom() || !state.playerToken) return;
  try {
    const payload = await fetchJson("/api/rooms/rematch", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
      }),
    });
    applyRoomPayload(payload);
    setScreen("draft", { renderAfter: false });
    render();
  } catch (error) {
    const payload = error.state || null;
    if (payload) {
      applyRoomPayload(payload, { preserveScreen: false });
      render();
    }
    reportRoomError(error.error || (state.room?.mode === "bp" ? "下一局 BP 准备失败。" : "同配置再战准备失败。"));
  }
}

export async function leaveFinishedBattle() {
  if (state.room?.tutorial || state.room?.practice) return exitTutorial();
  state.holdBattleView = false;
  state.settlementPostgame = null;
  state.settlementSeats = null;
  const launch = currentBattleLaunch();
  if (!launch.allowLobby || launch.source === "campaign") {
    exitBattle();
    return;
  }
  if (state.room?.status === "finished" && state.playerToken && state.room.viewer_is_host) {
    await restartRoomDraft();
    return;
  }
  setScreen("draft");
}

export async function deleteRoom() {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  const confirmed = await confirmDialog({
    title: "删除房间",
    body: `房间 ${state.room.room_id} 将被关闭，所有玩家都会离开房间。`,
    confirmLabel: "删除房间",
    tone: "danger",
  });
  if (!confirmed) return;
  const deletedRoomId = state.room.room_id;
  try {
    const payload = await fetchJson("/api/rooms/delete", {
      method: "POST",
      body: JSON.stringify({
        room_id: deletedRoomId,
        player_token: state.playerToken,
      }),
    });
    resetRoomSession({ rooms: payload.rooms || [], roomId: deletedRoomId });
    render();
    $("lobby-caption").textContent = `房间 ${deletedRoomId} 已删除。`;
  } catch (error) {
    $("lobby-caption").textContent = error.error || "删除房间失败。";
  }
}

function surrenderConsequences() {
  const team = battleTeamLabel(viewerTeamId());
  const continues = (state.battle.living_teams || roomTeamIds(state.room)).length > 2;
  return `${team}全队将立即出局，${continues ? "其余队伍继续战斗" : "本局结束"}。此操作不可撤销。`;
}

export async function leaveRoom() {
  if (!hasRoom()) return;
  const leftRoomId = state.room.room_id;
  const inBattle = Boolean(hasBattle() && !isGameOver() && state.room.viewer_player_id && state.room.can_surrender !== false);
  const confirmed = await confirmDialog({
    title: "离开房间",
    body: inBattle
      ? `离开视为投降。${surrenderConsequences()}`
      : state.room.status === "bp" ? "离开会取消本次禁选，所有玩家回到房间大厅。"
      : "将退出当前房间并返回房间列表。",
    confirmLabel: "离开房间",
    tone: inBattle ? "danger" : "default",
  });
  if (!confirmed) return;
  const caption = `你已离开房间 ${leftRoomId}。`;
  state.homeFlow = "skirmish";
  state.modePickerOpen = false;
  state.suppressRoomId = leftRoomId;
  try {
    if (state.playerToken && state.room.viewer_player_id !== null) {
      const payload = await fetchJson("/api/rooms/leave", {
        method: "POST",
        body: JSON.stringify({
          room_id: leftRoomId,
          player_token: state.playerToken,
        }),
      });
      resetRoomSession({ rooms: payload.rooms || [], roomId: leftRoomId });
    } else {
      resetRoomSession({ roomId: leftRoomId });
    }
  } catch (error) {
    resetRoomSession({ roomId: leftRoomId });
    $("lobby-caption").textContent = error.error || caption;
    setScreen("draft");
    return;
  }
  setScreen("draft");
  await refreshState({ preserveScreen: false });
  const note = $("lobby-caption");
  if (note) note.textContent = caption;
}

export async function setAiStyles({ heroAiStyle, armyAiStyle } = {}) {
  if (!hasRoom() || !hasBattle() || !state.playerToken || isGameOver() || isReplayMode()) return;
  try {
    const payload = await fetchJson("/api/rooms/ai-style", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        hero_ai_style: heroAiStyle,
        army_ai_style: armyAiStyle,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
  }
}

export async function setAiTakeover(enabled) {
  if (!hasRoom() || !hasBattle() || !state.playerToken || isGameOver() || isReplayMode()) return;
  try {
    const payload = await fetchJson("/api/rooms/ai-takeover", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        enabled: Boolean(enabled),
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    if (enabled) clearActionSelection();
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
  }
}

export async function toggleAiTakeover() {
  if (!hasRoom() || !hasBattle() || !state.playerToken || isGameOver() || isReplayMode()) return;
  if (state.room?.experience_kind === "tutorial" || state.room?.practice) return;
  if (isAiTakeover()) {
    await setAiTakeover(false);
    return;
  }
  const confirmed = await confirmDialog({
    title: "让 AI 接管",
    body: "确认后，AI 会代替你完成本局剩余操作，包括当前回合的武将行动和军队指令。你可以随时点「停止接管」收回控制。",
    confirmLabel: "开始接管",
  });
  if (!confirmed) return;
  await setAiTakeover(true);
}

export async function surrenderBattle() {
  if (!hasRoom() || !hasBattle() || !state.playerToken || isGameOver() || state.room.can_surrender === false) return;
  const confirmed = await confirmDialog({
    title: "投降",
    body: surrenderConsequences(),
    confirmLabel: "投降",
    tone: "danger",
  });
  if (!confirmed) return;
  try {
    const payload = await fetchJson("/api/rooms/surrender", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "投降失败，请确认当前战况。");
  }
}

export async function setRoomMode(modeCode) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  if (!modeCode || modeCode === state.room.mode) return;
  try {
    const payload = await fetchJson("/api/rooms/set-mode", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        mode: modeCode,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    const payload = error.state || null;
    if (payload) {
      applyRoomPayload(payload, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "切换房间模式失败。");
  }
}

async function postBpAction(action, fields) {
  if (!hasRoom() || !state.playerToken || state.room?.mode !== "bp") return;
  try {
    const payload = await fetchJson(`/api/rooms/bp/${action}`, {
      method: "POST",
      body: JSON.stringify({room_id: state.room.room_id, player_token: state.playerToken, ...fields}),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) applyRoomPayload(error.state, { preserveScreen: true });
    if (error.transport) render();
    else reportRoomError(error.error || "BP操作失败。");
  }
}

export const setBpTeamSize = (teamSize) => postBpAction("team-size", {team_size: teamSize});
export const setBpSettings = ({teamSize, levelCap, showWinCount, format, tierPool, tierRounds, ruleMode, fixedRule, rulePool}) => postBpAction("settings", {
  team_size: teamSize,
  level_cap: levelCap,
  show_win_count: showWinCount,
  bp_format: format,
  allow_same_hero: false,
  tier_pool: tierPool,
  tier_rounds: tierRounds,
  rule_mode: ruleMode,
  fixed_rule: fixedRule,
  rule_pool: rulePool,
});
export const setBpCaptain = (teamId, seatId) => postBpAction("captain", {team_id: teamId, seat_id: seatId});
// Send the step that rendered this button. A late click must never inherit
// a newer step from a poll or from a second tab using the same seat.
export const bpChoose = (heroCode, bp) => postBpAction("choose", {
  hero_code: heroCode,
  draft_id: bp.draft_id,
  step_index: bp.step_index,
  kind: bp.current_kind,
  participant_id: bp.current_team_id,
});
export const openBpAssign = () => postBpAction("open-assign", {});
export const setBpTeamAi = (teamId, enabled) => postBpAction("team-ai", {team_id: teamId, enabled});
export const bpAssign = (heroCode, controller) => postBpAction("assign", {hero_code: heroCode, controller});

export async function setRandomRosterSize(rosterSize) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  const normalized = Math.max(1, Number.parseInt(rosterSize, 10) || 1);
  if (normalized === randomRoomRosterSize()) return;
  try {
    const payload = await fetchJson("/api/rooms/set-random-roster-size", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        random_roster_size: normalized,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    const payload = error.state || null;
    if (payload) {
      applyRoomPayload(payload, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "设置随机模式人数失败。");
  }
}

export async function setRoomSeatCount(seatCount, randomRosterSize) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  const normalized = Math.max(Number(state.room?.seat_count_min || 2), Math.min(Number(state.room?.seat_count_max || 4), Number.parseInt(seatCount, 10) || 2));
  if (normalized === Number(state.room?.seat_count || 2)) return;
  try {
    const payload = await fetchJson("/api/rooms/set-seat-count", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        seat_count: normalized,
        random_roster_size: randomRosterSize,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "调整席位数失败。");
  }
}

export async function removeRoomSeat(seatId) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  try {
    const payload = await fetchJson("/api/rooms/remove-seat", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        seat_id: seatId,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "删除席位失败。");
  }
}

export async function claimRoomSeat(seatId) {
  if (!hasRoom() || !state.playerToken) return;
  try {
    const payload = await fetchJson("/api/rooms/claim-seat", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        seat_id: seatId,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "接管席位失败。");
  }
}

export async function setRoomArmyEnabled(enabled) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  try {
    const payload = await fetchJson("/api/rooms/set-army-enabled", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        enabled: Boolean(enabled),
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    reportRoomError(error.error || "士兵配置开关失败。");
  }
}

export async function setRoomTurnTimeout(seconds) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  const allowed = new Set([0, 30, 60, 120]);
  const normalized = allowed.has(Number.parseInt(seconds, 10)) ? Number.parseInt(seconds, 10) : 0;
  if (normalized === Number(state.room?.turn_timeout_seconds ?? 0)) return;
  try {
    const payload = await fetchJson("/api/rooms/set-turn-timeout", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        turn_timeout_seconds: normalized,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "设置回合时限失败。");
  }
}

export async function setRoomBoardSize(width, height) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  const clamp = (value) => Math.max(6, Math.min(100, Number.parseInt(value, 10) || 10));
  const nextWidth = clamp(width);
  const nextHeight = clamp(height);
  if (nextWidth === Number(state.room?.board_width || 10) && nextHeight === Number(state.room?.board_height || 10)) {
    return;
  }
  try {
    const payload = await fetchJson("/api/rooms/set-board-size", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        board_width: nextWidth,
        board_height: nextHeight,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "设置战场大小失败。");
  }
}

export async function setRoomChessBattleSpeed(speed) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  const allowed = [0.5, 1, 2, 4, 6, 8, 16];
  const next = allowed.includes(Number(speed)) ? Number(speed) : 1;
  if (next === Number(state.room?.chess_battle_speed ?? 1)) return;
  try {
    const payload = await fetchJson("/api/rooms/set-chess-speed", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        chess_battle_speed: next,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "设置交战速度失败。");
  }
}

export async function setRoomChessPrep(seconds) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  const allowed = [0, 30, 45, 60, 90];
  const next = allowed.includes(Number(seconds)) ? Number(seconds) : 90;
  if (next === Number(state.room?.chess_prep_seconds ?? 90)) return;
  try {
    const payload = await fetchJson("/api/rooms/set-chess-prep", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        chess_prep_seconds: next,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "设置备战时间失败。");
  }
}

export async function autoConfigureRoom(options = {}) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host || state.room?.status !== "lobby") return;
  const method = options.method === "team" && state.room.mode === "classic"
    ? "team" : options.method === "points" ? "points" : "count";
  try {
    const payload = await fetchJson("/api/rooms/auto-configure", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        method,
        count: Number.parseInt(options.count, 10) || 3,
        points: Number.parseInt(options.points, 10) || 15,
        allow_duplicates: Boolean(options.allowDuplicates),
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "自动配置失败。");
  }
}

export async function setRoomHeroLimit(heroLimit, byTeam = false) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  const normalized = Math.max(0, Math.min(20, Number.parseInt(heroLimit, 10) || 0));
  if (byTeam
    ? !state.room.hero_limit && normalized === Number(state.room.classic_team_size || 0)
    : !state.room.classic_team_size && normalized === Number(state.room.hero_limit || 0)) return;
  try {
    const payload = await fetchJson("/api/rooms/set-hero-limit", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        ...(byTeam ? { classic_team_size: normalized } : { hero_limit: normalized }),
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "设置武将数量上限失败。");
  }
}

export async function setRoomSeatTeam(seatId, teamId) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  try {
    const payload = await fetchJson("/api/rooms/set-seat-team", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        seat_id: Number(seatId),
        team_id: Number(teamId),
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "调整席位队伍失败。");
  }
}

export async function fillEmptySeatsWithAi() {
  if (!state.playerToken || !state.room?.viewer_is_host || state.room.mode !== "autochess") return;
  await submitLobbyAction("set-seat-controller", {fill_open_seats: true, controller_type: "ai"});
}

export async function setRoomSeatController(seatId, controllerType) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host) return;
  try {
    const payload = await fetchJson("/api/rooms/set-seat-controller", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        seat_id: Number(seatId),
        has_hero_catalog: Boolean(state.heroes?.length),
        controller_type: controllerType,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "调整席位状态失败。");
  }
}

export async function setSeatArmyComposition(seatId, armyCounts) {
  if (!hasRoom() || !state.playerToken) return;
  try {
    const payload = await fetchJson("/api/rooms/set-army-composition", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        seat_id: seatId != null ? Number(seatId) : undefined,
        army_counts: armyCounts,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "调整士兵数量失败。");
  }
}

export async function setArmyOrder(order, direction, teamId = null, kind = null, stride = null, ammo = null) {
  if (!hasRoom() || !state.playerToken) return;
  try {
    const payload = await fetchJson("/api/rooms/set-army-order", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        order,
        direction,
        team_id: teamId != null ? Number(teamId) : undefined,
        kind: kind || undefined,
        stride: stride || undefined,
        ammo: ammo || undefined,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "设置军队指令失败。");
  }
}

export async function setSeatRandomQuota(seatId, quota) {
  if (!hasRoom() || !state.playerToken || !state.room?.viewer_is_host || !isRandomRoomMode()) return;
  const normalized = Math.max(0, Number.parseInt(quota, 10) || 0);
  try {
    const payload = await fetchJson("/api/rooms/set-seat-random-quota", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        seat_id: Number(seatId),
        quota: normalized,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "调整随机配额失败。");
  }
}

export async function deleteListedRoom(roomId) {
  const confirmed = await confirmDialog({
    title: "删除房间",
    body: `房间 ${roomId} 将从列表里移除。正在里面的人需要重新建房。`,
    confirmLabel: "删除房间",
    tone: "danger",
  });
  if (!confirmed) return;
  try {
    const identity = loadStoredIdentity(roomId);
    const payload = await fetchJson("/api/rooms/delete", {
      method: "POST",
      body: JSON.stringify({
        room_id: roomId,
        player_token: identity.token || state.playerToken || "",
      }),
    });
    state.rooms = payload.rooms || [];
    if (state.room?.room_id === roomId) resetRoomSession({ rooms: state.rooms, roomId });
    render();
  } catch (error) {
    const caption = $("lobby-caption");
    if (caption) caption.textContent = error.error || "删除房间失败。";
  }
}

export function renderRoomListActive() {
  const list = $("room-list");
  if (!list) return;
  list.innerHTML = "";
  if (!roomSummaries().length) {
    const empty = document.createElement("div");
    empty.className = "room-list-empty";
    empty.textContent = "还没有房间";
    list.append(empty);
    return;
  }

  roomSummaries().forEach((room) => {
    const remembered = loadStoredIdentity(room.room_id);
    const face = roomModeFace(room);
    const card = document.createElement("article");
    card.className = `room-list-card is-mode-${face.tone}`;

    const plate = document.createElement("div");
    plate.className = "room-mode-plate";
    const plateTitle = document.createElement("strong");
    plateTitle.textContent = face.title;
    const plateHint = document.createElement("span");
    plateHint.textContent = face.hint;
    plate.append(plateTitle, plateHint);

    const main = document.createElement("div");
    main.className = "room-list-main";
    const head = document.createElement("div");
    head.className = "room-list-head";
    const code = document.createElement("strong");
    code.textContent = room.room_id;
    const stateTag = document.createElement("span");
    stateTag.className = `room-tag ${roomStateClass(room)}`;
    stateTag.textContent = roomStateLabel(room);
    head.append(code, stateTag);

    const hostSeat = (room.seats || []).find((seat) => seat.is_host);
    const meta = document.createElement("div");
    meta.className = "room-list-meta";
    const format = roomLineupFormat(room);
    meta.textContent = `房主 ${hostSeat?.name || "—"} · ${room.occupied_seat_count}/${room.seat_count} 席位${format ? " · " + format : ""}`;
    main.append(head, meta);

    const actions = document.createElement("div");
    actions.className = "room-list-actions";

    const primary = document.createElement("button");
    primary.disabled = Boolean(state.roomJoinBusy || state.roomCreateBusy);
    primary.className = room.can_join ? "primary" : "ghost";
    primary.textContent = room.can_join ? "\u52a0\u5165\u623f\u95f4" : "\u67e5\u770b\u623f\u95f4";
    primary.addEventListener("click", () => {
      if (room.can_join) {
        joinListedRoom(room.room_id);
        return;
      }
      openListedRoom(room.room_id);
    });
    actions.append(primary);

    if (remembered.token) {
      const resumeBtn = document.createElement("button");
      resumeBtn.disabled = Boolean(state.roomJoinBusy || state.roomCreateBusy);
      resumeBtn.className = "ghost";
      resumeBtn.textContent = "\u7ee7\u7eed\u539f\u8eab\u4efd";
      resumeBtn.addEventListener("click", () => resumeStoredSeat(room.room_id));
      actions.append(resumeBtn);
    }

    const emptyRoom = Number(room.human_seat_count || 0) === 0;
    if (!emptyRoom && Number(room.owner_user_id) === Number(state.authUser?.id || 0)) {
      const remove = document.createElement("button");
      remove.className = "ghost";
      remove.textContent = "删除";
      remove.addEventListener("click", () => deleteListedRoom(room.room_id));
      actions.append(remove);
    }

    main.append(actions);
    card.append(plate, main);
    if (emptyRoom) card.append(roomCardMore(room.room_id));
    list.append(card);
  });
}

function roomCardMore(roomId) {
  const more = document.createElement("div");
  more.className = "room-card-more";
  const toggle = document.createElement("button");
  toggle.type = "button";
  toggle.className = "room-card-more__toggle";
  toggle.textContent = "⋯";
  toggle.setAttribute("aria-label", "房间操作");
  const menu = document.createElement("div");
  menu.className = "room-card-more__menu";
  const remove = document.createElement("button");
  remove.type = "button";
  remove.textContent = "删除房间";
  remove.addEventListener("click", (event) => {
    event.stopPropagation();
    void deleteListedRoom(roomId);
  });
  menu.append(remove);
  more.append(toggle, menu);
  return more;
}

function roomModeFace(room) {
  const code = room?.mode || "classic";
  if (code === "bp") return { tone: "bp", title: "BP", hint: "禁选" };
  if (code === "autochess") return { tone: "chess", title: "自走棋", hint: "多路" };
  if (code === "random") return { tone: "battle", title: "战场对战", hint: "随机" };
  return { tone: "battle", title: "战场对战", hint: "选将" };
}

export async function startTutorialBattle(lessonId = "", options = {}) {
  if (state.quickStartBusy || !requireAuthForRoomEntry()) return false;
  if (typeof lessonId !== "string") lessonId = "";
  if (!state.profileReady) {
    openProfileModal();
    render();
    return false;
  }
  state.quickStartBusy = true;
  state.roomError = "";
  ui.roomRequestEpoch += 1;
  render();
  try {
    const payload = await fetchJson("/api/rooms/tutorial-start", {
      method: "POST",
      body: JSON.stringify({...options, player_name: effectiveProfileName(), lesson_id: lessonId}),
    });
    clearRoomView();
    state.holdBattleView = state.gameOverDismissed = false;
    state.playerToken = payload.player_token;
    saveStoredIdentity(payload.room.room_id, payload.player_token, payload.room.viewer_name || effectiveProfileName());
    if (lessonId !== "practice") {
      localStorage.setItem(lessonRoomKey(), payload.room.room_id);
      state.resumableTutorial = null;
      state.tutorialResumeError = "";
    }
    syncLocation("battle", payload.room.room_id);
    applyRoomPayload(payload, {preserveScreen: false});
    recordProductEvent("tutorial_start", {tutorial_id: lessonId || "first_battle"});
    return true;
  } catch (error) {
    state.roomError = error.error || "创建练习失败，请重试。";
    return false;
  } finally {
    state.quickStartBusy = false;
    render();
  }
}

async function practiceCommand(command) {
  if (!state.room?.practice || state.battleSubmitting || state.practiceBusy) return false;
  const roomId = state.room.room_id;
  state.practiceBusy = true;
  ui.roomRequestEpoch += 1;
  try {
    const payload = await fetchJson("/api/rooms/practice", {
      method: "POST",
      body: JSON.stringify({...command, room_id: roomId, player_token: state.playerToken,
        input_version: state.room.input_version}),
    });
    if (roomId !== state.room?.room_id) return false;
    state.holdBattleView = state.gameOverDismissed = false;
    state.roomError = "";
    clearActionSelection();
    applyRoomPayload(payload, {preserveScreen: false});
    return true;
  } catch (error) {
    if (roomId === state.room?.room_id) state.roomError = error.error || "操作失败，请重试。";
    return false;
  } finally {
    state.practiceBusy = false;
    render();
  }
}

export async function startQuickAiBattle({rematch = false} = {}) {
  if (state.quickStartBusy) return;
  if (!requireAuthForRoomEntry()) return;
  if (!state.profileReady) {
    openProfileModal();
    render();
    return;
  }
  let previousMatch = state.lastCompletedMatch;
  if (!previousMatch) {
    try {
      previousMatch = JSON.parse(localStorage.getItem(LAST_COMPLETED_MATCH_KEY) || "null");
    } catch (_error) {
      previousMatch = null;
    }
  }
  state.quickStartBusy = true;
  render();
  try {
    const payload = await fetchJson("/api/rooms/quick-ai-start", {
      method: "POST",
      body: JSON.stringify({player_name: effectiveProfileName()}),
    });
    state.playerToken = payload.player_token;
    saveStoredIdentity(payload.room.room_id, payload.player_token, payload.room.viewer_name || effectiveProfileName());
    syncLocation("battle", payload.room.room_id);
    applyRoomPayload(payload, {preserveScreen: false});
    await recordProductEvent("quick_ai_start", {
      match_id: payload.room.room_id,
      roster_code: payload.quick_ai?.player_roster_code || "steady_front",
      opponent_code: payload.quick_ai?.opponent_roster_code || "ranged_pressure",
    });
    await recordProductEvent("match_start", {match_id: payload.room.room_id, mode: "quick_ai"});
    if (rematch && previousMatch?.room_id) {
      await recordProductEvent("rematch_start", {
        match_id: previousMatch.room_id,
        mode: "quick_ai",
        duration_ms: Math.max(0, Date.now() - Number(previousMatch.completed_at || Date.now())),
      });
    }
    render();
  } catch (error) {
    state.homeLoadError = error.error || "快速 AI 对战创建失败，请重试。";
  } finally {
    state.quickStartBusy = false;
    render();
  }
}

export async function resumeTutorialBattle() {
  if (state.quickStartBusy || !state.resumableTutorial) return;
  if (!requireAuthForRoomEntry()) return;
  const remembered = {...state.resumableTutorial};
  state.quickStartBusy = true;
  render();
  try {
    const query = new URLSearchParams({
      room_id: remembered.room_id,
      player_token: remembered.player_token,
    });
    const payload = await fetchJson(`/api/rooms/state?${query.toString()}`);
    const tutorial = payload.room?.tutorial;
    if (payload.room?.experience_kind !== "tutorial" || !tutorial || tutorial.completed_at || payload.battle?.winner) {
      clearResumableTutorial();
      throw {error: "这场教学已经结束，请重新开始教学。"};
    }
    if (payload.room.viewer_player_id === null || payload.room.viewer_player_id === undefined) {
      clearResumableTutorial();
      throw {error: "上次教学的席位凭据已失效，请重新开始教学。"};
    }
    clearRoomView();
    state.holdBattleView = state.gameOverDismissed = false;
    state.playerToken = remembered.player_token;
    syncLocation("battle", remembered.room_id);
    applyRoomPayload(payload, {preserveScreen: false});
    recordProductEvent("tutorial_step", {
      tutorial_id: tutorial.lesson_id || "first_battle",
      step_id: tutorial.step_id,
      status: "resumed",
    });
    render();
  } catch (error) {
    state.tutorialResumeError = error.error || "恢复教学失败；你可以重试或重新开始。";
  } finally {
    state.quickStartBusy = false;
    render();
  }
}

export async function completeTutorialUnitSelection(unitId) {
  if (tutorialState()?.step_id !== "select_unit" || !unitId) return;
  const roomId = state.room.room_id;
  ui.roomRequestEpoch += 1;
  try {
    const previousStep = tutorialState()?.step_id;
    const payload = await fetchJson("/api/rooms/tutorial-select-unit", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room?.room_id,
        player_token: state.playerToken,
        unit_id: unitId,
      }),
    });
    if (roomId !== state.room?.room_id) return;
    applyRoomPayload(payload, {preserveScreen: true});
    recordProductEvent("tutorial_step", {tutorial_id: tutorialState()?.lesson_id || "first_battle", step_id: previousStep, status: "completed"});
    if (!tutorialState()?.lesson_id) recordProductEvent("tutorial_step", {tutorial_id: "first_battle", step_id: tutorialState()?.step_id, status: "started"});
    render();
  } catch (error) {
    if (roomId === state.room?.room_id) {
      state.roomError = error.error || "请再点一次己方武将。";
      render();
    }
  }
}

export function renderResumePanel() {
  const panel = $("resume-room-panel");
  const text = $("resume-room-text");
  const button = $("resume-room");
  if (!panel || !text) return;
  const identity = storedIdentityForCurrentRoom();
  const canReclaim = canReclaimSeatByName();
  const visible = Boolean(roomQueryId() && !viewerPlayerId() && !state.playerToken && (identity.token || canReclaim));
  panel.classList.toggle("hidden", !visible);
  if (!visible) return;
  if (identity.token) {
    text.textContent = `\u68c0\u6d4b\u5230\u8fd9\u4e2a\u6d4f\u89c8\u5668\u4e4b\u524d\u66fe\u4ee5\u201c${identity.name || "\u672a\u547d\u540d\u73a9\u5bb6"}\u201d\u8fdb\u5165\u5f53\u524d\u623f\u95f4\u3002\u4f60\u53ef\u4ee5\u76f4\u63a5\u7ee7\u7eed\u539f\u6765\u7684\u5e2d\u4f4d\u3002`;
    if (button) button.textContent = "\u7ee7\u7eed\u539f\u8eab\u4efd";
    return;
  }
  text.textContent = `\u5f53\u524d\u6635\u79f0\u201c${effectiveProfileName()}\u201d\u4e0e\u623f\u95f4\u91cc\u7684\u65e7\u5e2d\u4f4d\u5339\u914d\u3002\u5982\u679c\u4f60\u662f\u539f\u73a9\u5bb6\uff0c\u53ef\u4ee5\u7528\u8fd9\u4e2a\u6635\u79f0\u6062\u590d\u5e2d\u4f4d\u3002`;
  if (button) button.textContent = "\u6062\u590d\u5e2d\u4f4d";
}

export async function selectRoomHero(heroCode, delta = 1, seatId = null) {
  if (!hasRoom() || !state.playerToken) return;
  try {
    const payload = await fetchJson("/api/rooms/select-hero", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        hero_code: heroCode,
        delta,
        seat_id: seatId != null ? Number(seatId) : undefined,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    const payload = error.state || null;
    if (payload) {
      applyRoomPayload(payload, { preserveScreen: true });
      render();
    }
    reportRoomError(error.error || "选将失败。");
  }
}

export async function startRoomBattle() {
  if (!hasRoom() || !state.playerToken) return;
  if (state.room.status === "finished") {
    await restartRoomDraft();
    return;
  }
  await submitLobbyAction("start");
}

async function submitLobbyAction(action, fields = {}) {
  if (state.lobbySubmitting || state.connectionLostAt) return;
  const roomId = state.room.room_id;
  const token = state.playerToken;
  const stillHere = () => state.room?.room_id === roomId && state.playerToken === token;
  state.lobbySubmitting = true;
  ui.roomRequestEpoch += 1;
  try {
    render();
    const payload = await fetchJson(`/api/rooms/${action}`, {
      method: "POST",
      body: JSON.stringify({room_id: roomId, player_token: token, ...fields}),
    });
    if (!stillHere()) return;
    applyRoomPayload(payload, {preserveScreen: action !== "start"});
    if (action !== "start") return;
    if (state.room?.status === "bp") {
      setScreen("draft", { renderAfter: false });
    } else {
      setScreen(state.room?.mode === "autochess" ? "autochess" : "battle", { renderAfter: false });
    }
  } catch (error) {
    if (error instanceof Error) throw error;
    if (!stillHere() || error.transport) return;
    if (error.state) applyRoomPayload(error.state, {preserveScreen: true});
    state.roomError = error.error || "房间操作失败，请重新确认。";
  } finally {
    if (stillHere()) {
      state.lobbySubmitting = false;
      render();
    }
  }
}

export async function copyInviteLink() {
  const invite = state.room?.invite_url || state.room?.invite_path;
  if (!invite) return;
  const url = new URL(invite, window.location.href).href;
  try {
    await navigator.clipboard.writeText(url);
    if (!state.connectionLostAt) showConnectionNotice("邀请链接已复制", "ok", 2200);
  } catch {
    // 大厅轮询会重画标题，手动复制的内容留在独立弹层里。
    if (invite !== (state.room?.invite_url || state.room?.invite_path)) return;
    const link = document.createElement("textarea");
    link.readOnly = true;
    link.rows = 3;
    link.value = url;
    link.setAttribute("aria-label", "房间邀请链接");
    link.addEventListener("click", () => link.select());
    if (openAppOverlay({
      title: "请手动复制邀请链接",
      body: link,
      className: "invite-copy",
      dismissible: true,
      actions: [{label: "关闭"}],
    })) {
      link.focus();
      link.select();
    }
  }
}

export function leaveReplayMode({ renderAfter = true } = {}) {
  const previousChoice = pendingChoiceKey();
  state.replayMode = false;
  state.replayStepIndex = replayMeta().last_step_index || 0;
  state.battle = state.liveBattle;
  syncBattleVfxState();
  syncSelectedUnitAfterStateChange(previousChoice);
  if (renderAfter) render();
}

export async function loadReplayStep(stepIndex, { omniscient = state.replayOmniscient } = {}) {
  if (!hasRoom() || !replayMeta().available) return;
  const query = state.historicalMatchId
    ? new URLSearchParams({match_id: state.historicalMatchId, step_index: String(Math.max(0, Number(stepIndex) || 0))})
    : new URLSearchParams({room_id: state.room.room_id, step_index: String(Math.max(0, Number(stepIndex) || 0))});
  if (!state.historicalMatchId && state.playerToken) query.set("player_token", state.playerToken);
  if (!state.historicalMatchId && omniscient) query.set("omniscient", "1");
  try {
    const endpoint = state.historicalMatchId ? "/api/matches/replay" : "/api/rooms/replay";
    const payload = await fetchJson(`${endpoint}?${query.toString()}`);
    const previousBattle = state.battle;
    const previousChoice = pendingChoiceKey();
    if (!state.replayMode) globalThis.WujiangBattleFeedback?.clear?.();
    const adjacent = state.replayMode && Number(payload.replay?.step_index) === state.replayStepIndex + 1
      && Boolean(payload.replay?.omniscient) === Boolean(state.replayOmniscient);
    state.replayMode = true;
    state.replayStepIndex = Number(payload.replay?.step_index || 0);
    state.replayOmniscient = Boolean(payload.replay?.omniscient);
    const incoming = payload.battle || null;
    const incomingHasPieces = (incoming?.units || []).some((unit) => unit?.position)
      || (incoming?.destroyed_units || []).some((unit) => unit?.position || unit?.last_position);
    if (
      incoming?.winner
      && !incomingHasPieces
      && (state.battle?.units || []).some((unit) => unit?.position)
    ) {
      incoming.units = state.battle.units;
    }
    state.battle = incoming;
    syncBattleVfxState({hadBattle:adjacent, previousBattle});
    syncSelectedUnitAfterStateChange(previousChoice);
    render();
  } catch {
  }
}

export async function controlSimulation(action, speed = null) {
  if (!hasRoom() || !state.playerToken) return;
  try {
    const payload = await fetchJson("/api/rooms/simulation-control", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        action,
        ...(speed == null ? {} : { speed }),
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    if (!state.replayMode) {
      state.battle = state.liveBattle;
    }
    render();
  } catch (error) {
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
      render();
    }
  }
}

function canRetrySubmission() {
  const pending = state.battleRetry;
  return pending && pending.roomId === state.room?.room_id && pending.token === state.playerToken
    && pending.version === state.room.input_version && viewerHasTurn() && canInteract();
}

export function reconcileBattleSubmission() {
  if (!state.battleRetry) return;
  if (canRetrySubmission()) {
    const description = state.battleRetry.payload.type === "end_turn" ? "结束回合" : "连锁响应";
    showConnectionNotice("战局未推进，可重试「" + description + "」。", "resubmit", 12000);
  } else {
    state.battleRetry = null;
    showConnectionNotice("已同步最新战局，未重复提交。", "ok", 3000);
  }
}

export function retryBattleSubmission() {
  if (canRetrySubmission()) return performAction(state.battleRetry.payload, true);
  state.battleRetry = null;
  showConnectionNotice("战局已变化，请查看当前回合。", "ok", 3000);
}

export async function performAction(payload, retry = false) {
  if (!canInteract()) return;
  if (!retry && state.effectSourceChoiceId
      && ((payload.type === "skill" && payload.skill_code === state.selectedActionCode)
        || (payload.type === "chain_react" && payload.action_code === state.selectedActionCode))) {
    payload = { ...payload, effect_source_unit_id: state.effectSourceChoiceId };
  }
  if (!retry) payload = wrapCopiedActionPayload(payload, selectedAction());
  if (state.battleRetry) showConnectionNotice();
  state.battleRetry = null;
  const phase = {end_turn:"结束回合", chain_skip:"跳过响应", chain_react:"提交响应"}[payload.type];
  const version = phase && state.room.input_version;
  const action = version ? {...payload, _input_version:version} : payload;
  const previousTutorial = tutorialState();
  const roomId = state.room.room_id;
  const token = state.playerToken;
  const stillHere = () => state.room?.room_id === roomId && state.playerToken === token;
  state.battleSubmitting = true;
  state.battleSubmission = phase || "提交操作";
  ui.roomRequestEpoch += 1;
  const started = Date.now();
  const showWait = () => {
    if (!stillHere() || state.connectionLostAt) return;
    const seconds = Math.floor((Date.now() - started) / 1000);
    showConnectionNotice(state.battleSubmission + " · 等待服务器 " + seconds + " 秒");
    pending = setTimeout(showWait, 1000);
  };
  let pending = setTimeout(showWait, 1000);
  try {
    render();
    const response = await fetchJson("/api/rooms/action", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room?.room_id,
        player_token: state.playerToken,
        action,
      }),
    });
    if (!stillHere()) return;
    if (!state.connectionLostAt) showConnectionNotice();
    applyRoomPayload(response);
    const currentTutorial = tutorialState();
    if (currentTutorial?.lesson_id) {
      if (currentTutorial.completed_at) recordProductEvent("tutorial_complete", {
        tutorial_id: currentTutorial.lesson_id,
        duration_ms: Math.round((currentTutorial.completed_at - currentTutorial.started_at) * 1000),
      });
      else if (previousTutorial?.step_id !== currentTutorial.step_id) recordProductEvent("tutorial_step", {
        tutorial_id: currentTutorial.lesson_id, step_id: previousTutorial?.step_id, status: "completed",
      });
    } else if (!state.room?.practice) {
      recordProductEvent("action_succeeded", {
        match_id: state.room?.room_id || "",
        mode: currentTutorial ? "tutorial" : state.room?.mode || "room",
        action_type: payload.type || "unknown",
      });
      if (previousTutorial && currentTutorial && previousTutorial.step_id !== currentTutorial.step_id) {
        recordProductEvent("tutorial_step", {tutorial_id: "first_battle", step_id: previousTutorial.step_id, status: "completed"});
        recordProductEvent("tutorial_step", {tutorial_id: "first_battle", step_id: currentTutorial.step_id, status: "started"});
      }
    }
    if (previousTutorial && !previousTutorial.first_effective_action_at && currentTutorial?.first_effective_action_at) {
      recordProductEvent("first_effective_action", {
        tutorial_id: currentTutorial.lesson_id || "first_battle",
        action_type: payload.type,
        duration_ms: Math.max(0, Math.round((currentTutorial.first_effective_action_at - currentTutorial.started_at) * 1000)),
      });
    }
    clearActionSelection();
  } catch (error) {
    if (error instanceof Error) throw error;
    if (!stillHere()) return;
    if (error.transport) {
      if (version) state.battleRetry = {roomId, token, payload, version};
      return;
    }
    if (error.state) {
      applyRoomPayload(error.state, { preserveScreen: true });
    }
    showConnectionNotice(error.error || "操作未生效，请确认当前回合后重试。", "error", 4800);
    recordProductEvent("invalid_action", {
      match_id: state.room?.room_id || "",
      mode: tutorialState() ? "tutorial" : state.room?.mode || "room",
      action_type: payload.type || "unknown",
      reason: error.error || "rejected",
    });
  } finally {
    clearTimeout(pending);
    if (stillHere()) {
      state.battleSubmitting = false;
      state.battleSubmission = "";
      render();
    }
  }
}

export async function toggleRoomReady() {
  const seat = currentRoomSeat();
  if (!hasRoom() || !state.playerToken || !seat?.is_human || state.room.status !== "lobby") return;
  await submitLobbyAction("set-ready", {ready: !seat.ready});
}

const TUTORIAL_STEP_LABELS = {
  select_unit: "选中你的武将",
  move: "向敌人靠近",
  basic_attack: "进行普通攻击",
  active_skill: "使用主动技能",
  end_turn: "结束当前回合",
  chain_response: "完成一次连锁响应",
  win_objective: "独立赢下教学战",
};

export function renderTutorialGuide() {
  const guide = $("tutorial-guide");
  if (!guide) return;
  const tutorial = tutorialState();
  renderTraining({retry:retryTutorialStep, exit:exitTutorial, start:startTutorialBattle, command:practiceCommand});
  guide.classList.toggle("hidden", !tutorial || !!tutorial.lesson_id);
  if (!tutorial || tutorial.lesson_id) return;
  const ids = Object.keys(TUTORIAL_STEP_LABELS);
  const currentIndex = Math.max(0, ids.indexOf(tutorial.step_id));
  const reviewIndex = Math.max(0, currentIndex - state.tutorialHistoryOffset);
  const reviewId = ids[reviewIndex];
  const reviewing = state.tutorialHistoryOffset > 0;
  $("tutorial-step-count").textContent = `步骤 ${currentIndex + 1}/${ids.length}`;
  $("tutorial-objective").textContent = tutorial.completed_at ? "教学完成" : "目标：击败艾莉";
  $("tutorial-title").textContent = reviewing ? `回顾：${TUTORIAL_STEP_LABELS[reviewId]}` : tutorial.step.title;
  $("tutorial-instruction").textContent = reviewing
    ? "这是已经完成的步骤说明；战局不会回滚。点击当前步骤可回到正在进行的目标。"
    : tutorial.step.instruction;
  guide.classList.toggle("is-collapsed", state.tutorialGuideCollapsed);
  $("tutorial-back-note").disabled = currentIndex === 0;
  $("tutorial-back-note").textContent = reviewing ? "当前步骤" : "上一步说明";
  $("tutorial-retry").disabled = tutorial.step_id !== "win_objective" || !tutorial.can_retry_checkpoint;
  $("tutorial-skip-note").textContent = state.tutorialGuideCollapsed ? "展开说明" : "跳过说明";
  if (tutorial.completed_at && !state.tutorialCompletionRecorded) {
    state.tutorialCompletionRecorded = true;
    const durationMs = Math.max(0, Math.round((tutorial.completed_at - tutorial.started_at) * 1000));
    recordProductEvent("tutorial_complete", {tutorial_id: "first_battle", duration_ms: durationMs});
    recordProductEvent("match_end", {match_id: state.room.room_id, mode: "tutorial", result: "win", duration_ms: durationMs});
  }
}

export async function retryTutorialStep() {
  const tutorial = tutorialState();
  if (!tutorial || !tutorial.can_retry_checkpoint || state.quickStartBusy) return;
  const roomId = state.room.room_id;
  clearActionSelection();
  state.quickStartBusy = true;
  ui.roomRequestEpoch += 1;
  try {
    const payload = await fetchJson("/api/rooms/tutorial-retry", {
      method: "POST",
      body: JSON.stringify({room_id: roomId, player_token: state.playerToken}),
    });
    if (roomId !== state.room?.room_id) return;
    state.holdBattleView = state.gameOverDismissed = false;
    state.roomError = "";
    applyRoomPayload(payload, {preserveScreen: false});
    if (tutorial.lesson_id) localStorage.setItem(lessonRoomKey(), roomId);
    recordProductEvent("tutorial_step", {tutorial_id: tutorial.lesson_id || "first_battle", step_id: tutorial.step_id, status: "retried"});
  } catch (error) {
    if (roomId === state.room?.room_id) state.roomError = error.error || "重试失败，请稍后再试。";
  } finally {
    state.quickStartBusy = false;
    render();
  }
}

export function exitTutorial(destination) {
  const tutorial = tutorialState();
  if (!tutorial && !state.room?.practice) return;
  if (tutorial) {
    if (!tutorial.completed_at) recordProductEvent("tutorial_exit", {
      tutorial_id: tutorial.lesson_id || "first_battle", step_id: tutorial.step_id,
      reason: "player_exit", duration_ms: Math.max(0, Math.round((Date.now()/1000 - tutorial.started_at)*1000)),
    });
    state.resumableTutorial = tutorial.completed_at || state.battle?.winner ? null : {
      room_id: state.room.room_id, player_token: state.playerToken, step_title: tutorial.step?.title,
      step_id: tutorial.step_id, lesson_id: tutorial.lesson_id,
    };
  }
  if (state.room?.practice || tutorial?.completed_at) {
    const room_id = state.room.room_id;
    const player_token = state.playerToken;
    clearStoredIdentity(room_id);
    // A lesson in progress retains its seat and checkpoint for resuming.
    fetchJson("/api/rooms/delete", {method:"POST", body:JSON.stringify({room_id, player_token})}).catch(()=>{});
  }
  state.academyPage = !tutorial ? "practice" :
    courses.findIndex(item => item[0] === tutorial.lesson_id) >= 6 ? "special" : "start";
  clearRoomView();
  state.holdBattleView = false;
  state.battleLaunch = null;
  const play = destination === "skirmish" && tutorial?.completed_at;
  state.homeFlow = play ? "skirmish" : "tutorial";
  state.modePickerOpen = !!play;
  syncLocation("draft", "");
  setScreen("draft");
  refreshState({preserveScreen: false});
}

export function restartFromGameOver() {
  if (!currentBattleLaunch().allowRematch) return;
  const tutorial = tutorialState();
  if (!tutorial) {
    if (state.room?.experience_kind === "quick_ai") {
      startQuickAiBattle({rematch: true});
      return;
    }
    restartRoomDraft();
    return;
  }
  if (state.battle?.winner === 1) startTutorialBattle();
  else retryTutorialStep();
}

export function onActionClick(action, effectSourceId = "", shieldSelfId = "") {
  if (!canInteract()) return;
  const previousEffectSourceId = state.effectSourceChoiceId || "";
  if (action.kind === "hell_dragon_return") {
    performAction({ type: "hell_dragon_return", unit_id: action.unit_id, x: action.x, y: action.y });
    return;
  }
  if (action.kind === "damage_choice") {
    performAction({ type: "damage_choice", unit_id: state.battle.pending_damage_choice.unit_id,
      stat_name: action.stat_name, target_unit_id: action.target_unit_id });
    return;
  }
  state.sidebarExpanded = "command";
  state.mimicChoice = null;
  state.effectSourceChoiceId = effectSourceId;
  if (isChainMode() && action.code === "chain_skip") {
    performAction({ type: "chain_skip" });
    return;
  }

  if (!isChainMode() && !actionNeedsTarget(action)) {
    if (action.kind === "skill") {
      performAction({
        type: "skill",
        unit_id: state.selectedUnitId,
        skill_code: action.code,
        ...(effectSourceId ? { effect_source_unit_id: effectSourceId } : {}),
      });
      return;
    }
    return;
  }

  if (state.selectedActionCode === action.code && previousEffectSourceId === effectSourceId) {
    clearActionSelection();
  } else {
    state.selectedActionCode = action.code;
    state.selectedActionSnapshot = action;
    state.hoveredActionCode = "";
    state.hoveredBoardCell = null;
    state.stagedPayload = shieldSelfId && isChainMode() && shieldSelfId === state.selectedUnitId
      ? {targetUnitIds:[shieldSelfId]} : null;
  }
  render();
}

export function attackTargetIdAtCell(action, x, y, occupant) {
  const preview = currentPreview();
  const key = positionKey({ x, y });
  const previewRestrictsCells = preview.cellKeys.size > 0;
  if (previewRestrictsCells && !preview.cellKeys.has(key)) {
    return "";
  }
  if (occupant && preview.targetIds.has(occupant.id) && unitIsSelectableTarget(occupant)) {
    return occupant.id;
  }
  return unitsAtCell(x, y)
    .filter((unit) => preview.targetIds.has(unit.id) && unitIsSelectableTarget(unit))
    .map((unit) => unit.id)[0] || "";
}
