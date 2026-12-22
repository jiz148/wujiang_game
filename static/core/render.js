// Top-level render scheduling: decides which screen renderers run.
import { ensureSelectedUnit, renderBattleConsole, renderBoardZoomControls, renderConnectionAndTurnState, renderHeader, renderMessage, renderReplayToolbar, renderRoomPanels } from '../core/events.js';
import { boardUnits, canInteract, fetchJson, isChainMode, isDamageChoiceMode, isGameOver, isRespawnMode, roomQueryId, viewerHasTurn } from '../core/net.js';
import { applyScreen } from '../core/router.js';
import { state, ui } from '../core/state.js';
import { setScreen, syncModalIsolation, syncScreen } from '../core/ui.js';
import { renderProfilePanel, userLoggedIn } from '../platform/auth.js';
import { renderGate } from '../platform/gate.js';
import { clearAuthSession, refreshResumableTutorial, renderHomeFlow } from '../platform/home.js';
import { renderMenu } from '../platform/menu.js';
import { bindBattleHealth } from '../tactical/combat-impact.js';
import { clearUnitStatuses, renderUnitStatuses } from '../tactical/unit-status.js';
import { syncFieldInspector } from '../tactical/field-inspector.js';
import { isRoomConfigControlActive, isStrategyControlActive, renderProfileModal, renderStrategyPanel } from '../strategic/workbench.js';
import { renderActionForecast, renderActionPanel, renderArmyOrderBar, renderBattleEffects, renderBattleTurnBanner, renderBoard, renderBoardOverlays, renderChainPanel, renderGameOverOverlay, renderHoverCard, renderLogs, renderRoomActionButtons, renderScreens, renderSelectedCard, renderSidebarPanels, renderTargetCancelButton, renderTargetCompleteButton, renderUnitStrip } from '../tactical/battle-ui.js';
import { renderAutoConfigureDialog, renderHeroDetail, renderHeroPicker, renderRoomSetupDialog } from '../tactical/room-lobby.js';
import { renderTopbar } from './topbar.js';
import { applyRoomPayload, reconcileBattleSubmission, renderResumePanel, renderRoomListActive, renderTutorialGuide } from '../tactical/room-api.js';
import { clearActionSelection, clearRoomView, ensureDraftSelection, resetRoomSession, syncIdentityFromUrl } from '../tactical/session.js';
import { tutorialState } from '../tactical/vfx.js';
import { $ } from './dom.js';
import { connectionRestored, markConnectionLost, showConnectionNotice } from './connection.js';

export function render() {
  if (!userLoggedIn() || !["battle", "autochess"].includes(state.screen)) clearUnitStatuses();
  // 硬门禁：后端对所有开局接口都要求账号，未登录时渲染主内容毫无意义，
  // 只会让玩家浏览一圈后在点击时撞上 401。
  if (!userLoggedIn()) {
    state.screen = "gate";
    applyScreen();
    renderGate();
    return;
  }
  if (state.screen === "gate") state.screen = "menu";
  if (state.screen === "menu") {
    applyScreen();
    renderMenu();
    renderProfileModal();
    syncModalIsolation();
    return;
  }

  if (isGameOver()) clearActionSelection();
  document.body.classList.toggle("battle-mode", state.screen === "battle" || state.screen === "autochess");
  ensureDraftSelection();
  ensureSelectedUnit();
  const preserveRoomConfig = isRoomConfigControlActive();
  const preserveStrategyControl = isStrategyControlActive();
  // 特效在状态到达时就已经画上。如果这里前面某一步抛错，棋盘会停在旧位置，
  // 看起来就像只有特效在动。棋盘单独画，不跟着旁边的面板一起失败。
  try {
    renderScreens();
    renderTopbar();
    renderProfilePanel();
    renderHomeFlow();
    if (!preserveStrategyControl) renderStrategyPanel();
    renderProfileModal();
    if (!preserveRoomConfig) renderRoomPanels();
    renderRoomSetupDialog();
    renderAutoConfigureDialog();
    renderHeroPicker();
    renderHeroDetail();
    syncModalIsolation();
    renderResumePanel();
    renderRoomListActive();
    renderHeader();
    renderConnectionAndTurnState();
    renderBattleTurnBanner();
    renderBattleConsole();
    renderBoardZoomControls();
    renderMessage();
    renderBattleEffects();
  } catch (error) {
    console.error(error);
  }
  try {
    // These panels change the room available to the board and its camera.
    renderSidebarPanels();
    renderUnitStrip();
    renderTargetCancelButton();
    renderTargetCompleteButton();
    // Clear the preceding response banner before measuring the stage on chain exit.
    $("lesson-guide")?.parentElement.classList.toggle("has-lesson", !!(state.screen === "battle" && state.room?.tutorial?.lesson_id));
    renderChainPanel();
    renderBoard();
    renderBoardOverlays();
    const stage = $("board-stage");
    const host = stage.closest(".battle-canvas");
    syncFieldInspector(stage, state.screen === "battle" ? state.battle : null);
    if (state.screen === "battle" && state.battle) {
      renderUnitStatuses({host, stage, units: boardUnits(), battleId: state.room?.match_id || state.room?.room_id});
    } else {
      clearUnitStatuses(host);
    }
  } catch (error) {
    console.error(error);
  }
  try {
    renderSelectedCard();
    renderHoverCard();
    bindBattleHealth();
    renderActionPanel();
    renderActionForecast();
    renderArmyOrderBar();
    renderLogs();
    renderGameOverOverlay();
    renderReplayToolbar();
    renderTutorialGuide();
    renderRoomActionButtons();
  } catch (error) {
    console.error(error);
  }
  const tutorial = tutorialState();
  const tutorialStepId = tutorial?.step_id;
  const endTurn = $("end-turn");
  const reviewResults = Boolean(isGameOver() && state.battle && state.screen === "battle");
  const completedLesson = !!(tutorial?.lesson_id && tutorial.completed_at);
  endTurn.classList.toggle("primary", !completedLesson);
  endTurn.classList.toggle("ghost", completedLesson);
  if (completedLesson) {
    endTurn.textContent = "去对战";
    endTurn.disabled = !!state.quickStartBusy || state.battleSubmitting;
    $("skip-chain").disabled = true;
    return;
  }
  endTurn.textContent = reviewResults ? "查看结果" : state.battleSubmitting ? "提交中…" : "结束回合";
  endTurn.disabled = reviewResults
    ? false
    : !canInteract() || !viewerHasTurn() || isChainMode() || isRespawnMode() || isDamageChoiceMode()
      || Boolean(tutorialState()?.lesson_id
        ? !tutorialState().step.allowed.some(code => code === "end_turn" || code === "all")
        : tutorialStepId && !["end_turn", "win_objective"].includes(tutorialStepId));
  $("skip-chain").disabled = !canInteract() || !isChainMode()
    || !!(tutorialState()?.lesson_id && !tutorialState().step.allowed.some(c => c === "chain_skip" || c === "all"));
}

function lobbySyncSignature() {
  const room = state.room;
  if (!room) return "";
  return JSON.stringify({
    room_id: room.room_id,
    status: room.status,
    mode: room.mode,
    hero_limit: room.hero_limit,
    classic_team_size: room.classic_team_size,
    classic_effective_team_size: room.classic_effective_team_size,
    board_width: room.board_width,
    board_height: room.board_height,
    turn_timeout_seconds: room.turn_timeout_seconds,
    round_limit: room.round_limit,
    seat_count: room.seat_count,
    team_ids: room.team_ids,
    random_roster_size: room.random_roster_size,
    can_start: room.can_start,
    start_blocker: room.start_blocker,
    viewer_player_id: room.viewer_player_id,
    roomError: state.roomError,
    // 禁选进度不会改变席位或房间状态；另一队队长仍须收到重绘。
    bp: room.mode === "bp" ? room.bp : null,
    autochess_version: room.mode === "autochess" ? room.autochess?.version : null,
    seats: (room.seats || []).map((seat) => [
      seat.player_id,
      seat.name,
      seat.ready,
      seat.is_ai,
      seat.controller_type,
      seat.team_id,
      seat.hero_counts,
      seat.hero_total_count,
      seat.connection_status,
      seat.random_quota,
      seat.classic_quota,
      seat.classic_limit,
    ]),
  });
}

export async function refreshState({ preserveScreen = true } = {}) {
  if (state.historicalMatchId) return;
  if (ui.refreshInFlight || state.battleSubmitting || state.lobbySubmitting || state.roomJoinBusy) return;
  // Starting the next lesson retires the old practice room on the server.
  if (state.quickStartBusy && state.room?.tutorial) return;
  syncIdentityFromUrl();
  ui.refreshInFlight = true;
  // 轮询期间可能已建房、退出或完成一步操作，迟到的快照不能撤销新画面。
  const requestedRoom = state.room;
  const requestedId = roomQueryId();
  const epoch = ui.roomRequestEpoch;
  const authToken = state.authToken;
  const superseded = () => requestedRoom !== state.room || requestedId !== roomQueryId()
    || ui.roomRequestEpoch !== epoch || authToken !== state.authToken;
  let waitTimer = 0;
  try {
    const roomId = requestedId;
    if (!roomId) {
      ui.lastLobbyRenderSignature = "";
      const payload = await fetchJson("/api/heroes", {timeoutMs: 8000});
      if (superseded()) return;
      if (!Array.isArray(payload?.heroes)) throw {transport: true};
      connectionRestored();
      state.homeLoadError = "";
      state.heroes = payload.heroes;
      state.rooms = payload.rooms || [];
      state.onboarding = payload.onboarding || state.onboarding;
      state.room = null;
      state.battle = null;
      state.liveBattle = null;
      state.replayMode = false;
      state.replayStepIndex = 0;
      state.replayOmniscient = false;
      state.playerToken = "";
      await refreshResumableTutorial();
      if (superseded() || !userLoggedIn()) return;
      syncScreen({ preferBattle: false });
      const homeRenderSignature = JSON.stringify({
        rooms: (state.rooms || []).map((room) => [
          room.room_id,
          room.status,
          room.mode,
          room.updated_at,
          room.occupied_seat_count,
          room.human_seat_count,
          room.seat_count,
          room.player_count,
          room.is_full,
          room.can_join,
          (room.seats || []).map((seat) => [seat.name, seat.occupied, seat.is_ai, seat.ready]),
        ]),
        campaigns: (state.strategyCampaigns || []).map((campaign) => [
          campaign.id,
          campaign.updated_at,
          campaign.status,
          campaign.world?.current_month,
          campaign.resume?.can_resume,
          campaign.resume?.online_initial_user_ids,
          campaign.resume?.ready_user_ids,
          campaign.resume?.drafting_user_ids,
          campaign.resume?.proxy_ai_user_ids,
        ]),
        authenticatedUserId: state.authUser?.id || 0,
        selectedCampaignId: state.strategyCampaign?.id || 0,
        resumableTutorial: state.resumableTutorial
          ? [state.resumableTutorial.room_id, state.resumableTutorial.step_id]
          : null,
        tutorialResumeError: state.tutorialResumeError,
      });
      if (homeRenderSignature === ui.lastHomeRenderSignature) return;
      ui.lastHomeRenderSignature = homeRenderSignature;
      render();
      return;
    }
    const query = new URLSearchParams({ room_id: roomId });
    if (state.playerToken) {
      query.set("player_token", state.playerToken);
    }
    // An AI confirmation can resolve the move and plan its follow-up in
    // this same request. Keep the previous board available for inspection.
    const waitingForAi = state.screen === "battle" && !state.replayMode && !state.connectionLostAt
      && !requestedRoom?.simulation?.paused && requestedRoom?.simulation?.pending_action?.actor_is_ai;
    if (waitingForAi) {
      const since = Date.now();
      const tick = () => {
        if (superseded() || state.screen !== "battle" || state.replayMode) return;
        const phase = $("turn-phase");
        if (phase) {
          phase.textContent = "AI 同步 " + Math.floor((Date.now() - since) / 1000) + "秒";
          phase.title = "等待服务器返回 AI 行动结果，可能还在计算下一步";
        }
        waitTimer = setTimeout(tick, 1000);
      };
      waitTimer = setTimeout(tick, 1100);
    }
    // Only the AI's read can include a long follow-up decision. Keep the
    // ordinary room poll and the player's command/retry deadlines unchanged.
    const payload = await fetchJson(`/api/rooms/state?${query.toString()}`, {
      timeoutMs: waitingForAi ? 30000 : 8000, abortOnOffline: Boolean(waitingForAi),
    });
    if (superseded()) return;
    if (payload?.room?.room_id !== roomId) throw {transport: true};
    const wasLost = Boolean(state.connectionLostAt);
    if (state.reconcilingAction) clearActionSelection();
    connectionRestored();
    applyRoomPayload(payload, { preserveScreen });
    if (state.battleRetry && (wasLost || state.battleRetry.version !== state.room?.input_version)) reconcileBattleSubmission();
    if (payload.battle_recovery?.status === "recovered") state.strategyBattleRecovery = null;
    // 大厅里别人没动的时候，整页重画只会把输入焦点和滚动位置打掉。
    // 对局里棋盘会变，所以有战场就每次都画。
    if (!state.liveBattle && !wasLost) {
      const signature = lobbySyncSignature();
      if (signature && signature === ui.lastLobbyRenderSignature) return;
      ui.lastLobbyRenderSignature = signature;
    }
    render();
  } catch (error) {
    if (error instanceof Error) throw error;
    if (superseded()) return;
    const fault = error;
    if (!fault.transport && fault.status === 401) {
      clearRoomView();
      clearAuthSession("登录已过期，请重新登录。");
      showConnectionNotice();
      render();
    } else if (requestedId && !fault.transport && [404, 410].includes(fault.status)) {
      state.homeFlow = "skirmish";
      resetRoomSession({roomId: requestedId});
      ui.pollBackoffMs = ui.nextHomePollAt = 0;
      state.roomError = "房间不存在或已关闭，请向房主确认新的邀请链接。";
      showConnectionNotice(state.roomError, "error", 6000);
      render();
    } else if (fault.state) {
      connectionRestored();
      applyRoomPayload(fault.state, { preserveScreen });
      render();
    } else {
      if (fault.battle_recovery?.can_restart_from_prebattle) {
        state.strategyBattleRecovery = fault.battle_recovery;
        state.strategyMessage = fault.error || "战略战斗检查点不可恢复，可从战前快照安全重开。";
        setScreen("draft", { renderAfter: false });
        render();
        return;
      }
      if (!requestedId) state.homeLoadError = fault.error || "加载英雄列表失败。";
      markConnectionLost();
      if (state.room) render();
    }
  } finally {
    if (waitTimer) clearTimeout(waitTimer);
    ui.refreshInFlight = false;
  }
}
