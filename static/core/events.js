// DOM event wiring for every screen.
import { battleSeatLabel, battleTeamLabel, battleTeamOptions, roomLineupFormat } from '../tactical/teams.js';
import { activeBundles, activeOccupantAt, allUnits, canInteract, currentRespawnPrompt, fetchJson, hasBattle, hasRoom, inputPlayer, inspectBoardUnit, inspectedUnit, isChainMode, isDamageChoiceMode, isGameOver, isReplayMode, isRespawnMode, recordProductEvent, replayMeta, roomQueryId, simulationMeta, stagedBackstepRetreatCell, stagedBackstepTargetId, syncLocation, toggleSidebarPanel, unitById, viewerPlayerId, visibleUnitAt } from '../core/net.js';
import { refreshState, render } from '../core/render.js';
import { state, ui } from '../core/state.js';
import { directionOnlySelection, setStagedDirectionOnly, stagedDirectionOnly } from '../tactical/targeting.js';
import { skillPathSelection, stagedSkillPath } from '../tactical/targeting.js';
import { setStagedCellDirectionCode, setStagedSkillPaymentCode, stagedCellDirectionCode, stagedSkillPaymentCode } from '../tactical/targeting.js';
import { setScreen, syncScreen } from '../core/ui.js';
import { closeProfileModal, confirmProfile, effectiveProfileName, normalizeProfileName, openProfileModal, renderProfilePanel } from '../platform/auth.js';
import { bindLobbyControls } from '../platform/menu.js';
import { advanceStrategyMonth, exitStrategyCampaignView, joinStrategyCampaignByCode, openStrategyCampaignCreator, refreshStrategyCampaigns, returnToStrategyCampaign } from '../strategic/api.js';
import { connectionStatusLabel, readyStateLabel } from '../strategic/ui-base.js';
import { renderRecoveryButton, renderStrategyPanel } from '../strategic/workbench.js';
import { battleWinnerLabel, chainQueuedActionPrompt, hideTooltip, renderHoverCard, roomStateLabel, scheduleBoardOverlayRender, showTooltip } from '../tactical/battle-ui.js';
import { closeKeyboardHelp, focusMainContent, handleBattleKeyboard, onBoardClick, openKeyboardHelp } from '../tactical/board-input.js';
import { bindAttackInspection, scrollAttackPreview, setBoardHover } from '../tactical/attack-preview.js';
import { bindEnemyRange } from '../tactical/action-aim.js';
import { scrollBoardPeek } from '../tactical/tactical-peek.js';
import { bindTurnBar, visibleTurns } from '../tactical/turn-bar.js';
import { positionUnitStatuses } from '../tactical/unit-status.js';
import { canEditRoomSetup, canManageSeatArmy, canManageSeatRoster, classicQuotaLabel, closeAutoConfigure, closeHeroDetail, closeHeroPicker, closeRoomSetup, confirmAutoConfigure, confirmRoomSetup, isSeatLocked, openAutoConfigure, openHeroDetail, openHeroPicker, openRoomSetup, renderAutoConfigureDialog, renderHeroPicker, renderRoomSetupDialog, roomHeroLimit, seatHeroEntries, updateAutoConfigureDraft, updateRoomSetupDraft } from '../tactical/room-lobby.js';
import { renderBpPanel } from '../tactical/bp-ui.js';
import { bindAutoChessEvents, renderAutoChessPanel } from '../tactical/autochess-ui.js';
import { applyRoomPayload, canReclaimSeatByName, claimRoomSeat, closeModePicker, controlSimulation, copyInviteLink, createRoom, deleteRoom, exitTutorial, fillEmptySeatsWithAi, isRandomRoomMode, joinRoom, leaveFinishedBattle, leaveReplayMode, leaveRoom, loadReplayStep, openModePicker, performAction, removeRoomSeat, renderTutorialGuide, restartFromGameOver, resumeStoredSeat, resumeTutorialBattle, retryTutorialStep, roomModeMeta, selectRoomHero, setAiStyles, setRoomSeatController, setRoomSeatCount, setRoomSeatTeam, setSeatArmyComposition, setSeatRandomQuota, shouldShowLobbyPanel, startRoomBattle, startTutorialBattle, surrenderBattle, toggleAiTakeover, toggleRoomReady } from '../tactical/room-api.js';
import { clearActionSelection, leaveRoomView, loadStoredIdentity } from '../tactical/session.js';
import { bodyDirectionSelection, canCompleteTargetSelection, cellDirectionSelection, choicePatternSelection, controllerTypeLabel, crowFormationSelection, currentRoomSeat, hasCancelableTargetSelection, isBoardTargetSelectionActive, movePathSelection, multiUnitSelection, unitPathSelection, optionSelection, patternSelection, randomRoomRosterSize, reviveUnitCellSelection, roomSummaries, sanitizeRandomRosterSizeInput, seatHeroSummary, setStagedAttackVariant, setStagedBodyDirection, setStagedCellDirection, setStagedMultiDirection, setStagedOptionCode, setStagedPatternChoice, setStagedReviveUnitId, setStagedStatName, setStagedUnitCellsPlacements, setStagedUnitCellsTargetId, setStagedUnitDirection, setStagedUnitPathTargetId, stagedUnitPath, stagedUnitPathTargetId, stagedAttackActionPayload, stagedBodyCells, stagedBodyDirection, stagedCellDirection, stagedCellDirectionCell, stagedCrowFormationRavenIds, stagedCrowFormationTargetId, stagedMovePath, stagedMultiDirection, stagedMultiTargetIds, stagedOptionCode, stagedOptionTargetId, stagedPatternCells, stagedPatternChoiceCode, stagedReviveCell, stagedReviveUnitId, stagedStatCells, stagedStatName, stagedUnitCellsPlacements, stagedUnitDirection, stagedUnitDirectionTargetId, statCellSelection, unitCellsSelection, unitDirectionSelection } from '../tactical/targeting.js';
import { clearBattleVfx, selectedAction, tutorialState, unitBoundsRelativeToStage } from '../tactical/vfx.js';
import { positionCombatCues } from '../tactical/combat-cues.js';
import { boardChoiceHint, isBoardChoice } from '../tactical/board-choices.js';
import { allocationHint, promptAllocation } from '../tactical/stat-allocation.js';
import { createMenu } from './components.js';
import { $ } from './dom.js';

export function bindEvents() {
  document.querySelector(".skip-link")?.addEventListener("click", focusMainContent);
  window.addEventListener("hashchange", () => {
    if (window.location.hash === "#main-content") focusMainContent();
  });
  bindLobbyControls();
  bindAutoChessEvents();
  const readUnit = id => {
    const unit = unitById(id);
    if (!unit) return;
    inspectBoardUnit(unit);
    render();
  };
  bindTurnBar(() => {
    // WebKit can skip a board pointerleave during a redraw. Don't let an
    // old square replace the turn preview as the pointer enters its card.
    if (state.hoverPointer) setBoardHover(null);
    renderHoverCard();
  }, readUnit);
  bindAttackInspection(renderHoverCard, readUnit);
  bindEnemyRange();
  $("close-unit-details").addEventListener("click", () => {
    state.rightRailCollapsed = true;
    render();
  });
  $("profile-name-input").addEventListener("input", (event) => {
    state.profileDraftName = normalizeProfileName(event.target.value);
  });
  $("profile-name-input").addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      confirmProfile();
    }
  });
  const strategyJoinCode = $("strategy-join-code");
  if (strategyJoinCode) {
    strategyJoinCode.addEventListener("input", (event) => {
      state.strategyJoinCode = String(event.target.value || "").toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 6);
      event.target.value = state.strategyJoinCode;
      renderStrategyPanel();
    });
    strategyJoinCode.addEventListener("keydown", (event) => {
      if (event.key === "Enter") {
        event.preventDefault();
        joinStrategyCampaignByCode();
      }
    });
  }
  const strategyJoinHostFaction = $("strategy-join-host-faction");
  if (strategyJoinHostFaction) {
    strategyJoinHostFaction.addEventListener("change", (event) => {
      state.strategyJoinHostFaction = Boolean(event.target.checked);
    });
  }
  const strategyNewCampaign = $("strategy-new-campaign");
  if (strategyNewCampaign) strategyNewCampaign.addEventListener("click", openStrategyCampaignCreator);
  const strategyJoin = $("strategy-join");
  if (strategyJoin) strategyJoin.addEventListener("click", joinStrategyCampaignByCode);
  const strategyExitCampaign = $("strategy-exit-campaign");
  if (strategyExitCampaign) strategyExitCampaign.addEventListener("click", exitStrategyCampaignView);
  const strategyRefresh = $("strategy-refresh");
  if (strategyRefresh) strategyRefresh.addEventListener("click", () => refreshStrategyCampaigns());
  const strategyBrowserRefresh = $("strategy-browser-refresh");
  if (strategyBrowserRefresh) strategyBrowserRefresh.addEventListener("click", () => refreshStrategyCampaigns());
  const strategyAdvance = $("strategy-advance-month");
  if (strategyAdvance) strategyAdvance.addEventListener("click", advanceStrategyMonth);
  const startTutorial = $("start-tutorial");
  if (startTutorial) startTutorial.addEventListener("click", startTutorialBattle);
  $("toggle-battle-sound")?.addEventListener("click", () => globalThis.WujiangBattleFeedback?.toggle("sound"));
  $("toggle-battle-speed")?.addEventListener("click", () => globalThis.WujiangBattleFeedback?.toggle("speed"));
  $("toggle-colorblind-mode")?.addEventListener("click", () => globalThis.WujiangBattleFeedback?.toggle("colorblind"));
  $("toggle-combat-feed")?.addEventListener("click", () => globalThis.WujiangBattleFeedback?.toggle("combatFeed"));
  $("toggle-reduced-motion")?.addEventListener("click", () => {
    globalThis.WujiangBattleFeedback?.toggle("motion");
    clearBattleVfx();
  });
  $("open-keyboard-help")?.addEventListener("click", openKeyboardHelp);
  $("close-keyboard-help")?.addEventListener("click", closeKeyboardHelp);
  $("keyboard-help")?.addEventListener("click", (event) => {
    if (event.target === $("keyboard-help")) closeKeyboardHelp();
  });
  document.addEventListener("keydown", handleBattleKeyboard);
  const resumeTutorial = $("resume-tutorial");
  if (resumeTutorial) resumeTutorial.addEventListener("click", resumeTutorialBattle);
  const tutorialBack = $("tutorial-back-note");
  if (tutorialBack) tutorialBack.addEventListener("click", () => {
    state.tutorialHistoryOffset = state.tutorialHistoryOffset > 0 ? 0 : 1;
    renderTutorialGuide();
  });
  const tutorialRetry = $("tutorial-retry");
  if (tutorialRetry) tutorialRetry.addEventListener("click", retryTutorialStep);
  const tutorialSkip = $("tutorial-skip-note");
  if (tutorialSkip) tutorialSkip.addEventListener("click", () => {
    state.tutorialGuideCollapsed = !state.tutorialGuideCollapsed;
    const tutorial = tutorialState();
    if (tutorial) recordProductEvent("tutorial_step", {tutorial_id: "first_battle", step_id: tutorial.step_id, status: "skipped"});
    renderTutorialGuide();
  });
  const tutorialExit = $("tutorial-exit");
  if (tutorialExit) tutorialExit.addEventListener("click", exitTutorial);
  bindRoomLobbyDialogs();
  $("join-room-code").addEventListener("input", (event) => {
    event.target.value = event.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "").slice(0, 6);
    state.roomForm.joinRoomCode = event.target.value;
    renderProfilePanel();
  });
  $("profile-save").addEventListener("click", confirmProfile);
  $("profile-cancel").addEventListener("click", closeProfileModal);
  $("create-room").addEventListener("click", openModePicker);
  $("room-create-back")?.addEventListener("click", closeModePicker);
  $("mode-classic")?.addEventListener("click", () => createRoom("classic"));
  $("mode-bp")?.addEventListener("click", () => createRoom("bp"));
  $("mode-autochess")?.addEventListener("click", () => createRoom("autochess"));
  $("join-room").addEventListener("click", () => joinRoom());
  $("resume-room").addEventListener("click", () => resumeStoredSeat());
  $("recover-room").addEventListener("click", () => resumeStoredSeat());
  $("leave-room").addEventListener("click", leaveRoom);
  $("delete-room").addEventListener("click", deleteRoom);
  $("start-room").addEventListener("click", startRoomBattle);
  $("toggle-ready").addEventListener("click", toggleRoomReady);
  $("copy-invite").addEventListener("click", copyInviteLink);
  $("board-zoom-out").addEventListener("click", () => {
    adjustBoardZoom(-0.15);
  });
  $("board-zoom-reset").addEventListener("click", () => {
    resetBoardZoom();
  });
  $("board-zoom-in").addEventListener("click", () => {
    adjustBoardZoom(0.15);
  });
  $("bp-focus")?.addEventListener("click", () => {
    if (state.boardZoom > 1) return resetBoardZoom();
    setBoardZoom(1.85);
    const stage = $("board-stage").getBoundingClientRect();
    const bounds = unitBoundsRelativeToStage(inspectedUnit());
    if (!bounds) return;
    // 棋盘边缘的武将保留一侧视野，不把半屏留给空白区域。
    const board = $("board").getBoundingClientRect();
    const center = (shift, limit) => Math.max(-limit, Math.min(limit, shift));
    state.boardPanX = center(state.boardPanX + stage.width / 2 - (bounds.left + bounds.right) / 2,
      Math.max(0, (board.width - stage.width) / 2 + 14));
    state.boardPanY = center(state.boardPanY + stage.height / 2 - (bounds.top + bounds.bottom) / 2,
      Math.max(0, (board.height - stage.height) / 2 + 14));
    applyBoardCamera();
    scheduleBoardOverlayRender();
  });
  $("sim-speed")?.addEventListener("change", (event) => {
    if (!state.room?.viewer_is_host) return;
    controlSimulation("set_speed", Number(event.target.value || 1));
  });
  $("replay-step-back").addEventListener("click", () => {
    if (!replayMeta().available) return;
    loadReplayStep(Math.max(0, (isReplayMode() ? state.replayStepIndex : replayMeta().last_step_index) - 1));
  });
  $("replay-step-forward").addEventListener("click", () => {
    if (!replayMeta().available) return;
    const lastIndex = Number(replayMeta().last_step_index || 0);
    const nextIndex = Math.min(lastIndex, (isReplayMode() ? state.replayStepIndex : lastIndex) + 1);
    loadReplayStep(nextIndex);
  });
  $("replay-live").addEventListener("click", () => {
    if (state.historicalMatchId) setScreen("draft");
    else leaveReplayMode();
  });
  $("replay-pause").addEventListener("click", () => {
    if (!simulationMeta().can_control) return;
    controlSimulation(simulationMeta().paused ? "resume" : "pause");
  });
  $("replay-speed").addEventListener("change", (event) => {
    if (!state.room?.viewer_is_host) return;
    controlSimulation("set_speed", Number(event.target.value || 1));
  });
  const replayTimeline = $("replay-timeline");
  const stopReplayTimelineDrag = () => {
    state.replayTimelineDragging = false;
  };
  replayTimeline.addEventListener("pointerdown", () => {
    state.replayTimelineDragging = true;
  });
  replayTimeline.addEventListener("pointerup", stopReplayTimelineDrag);
  replayTimeline.addEventListener("pointercancel", stopReplayTimelineDrag);
  window.addEventListener("pointerup", stopReplayTimelineDrag);
  replayTimeline.addEventListener("input", (event) => {
    if (!replayMeta().available) return;
    loadReplayStep(Number(event.target.value || 0), { omniscient: state.replayOmniscient });
  });
  $("replay-omniscient").addEventListener("change", (event) => {
    state.replayOmniscient = Boolean(event.target.checked);
    if (isReplayMode()) {
      loadReplayStep(state.replayStepIndex, { omniscient: state.replayOmniscient });
    } else if (state.replayOmniscient) {
      loadReplayStep(replayMeta().last_step_index || 0, { omniscient: true });
    }
  });
  $("board-stage").addEventListener("wheel", (event) => {
    const target = event.target instanceof Element ? event.target : null;
    if (target?.closest("input, select, textarea, label, .is-choice-panel, .board-hint__actions")) return;
    const overlay = $("game-over-overlay");
    if (overlay && !overlay.classList.contains("hidden")) {
      const card = overlay.querySelector(".game-over-card");
      if (card && typeof event.preventDefault === "function") event.preventDefault();
      if (card) card.scrollTop += Number(event.deltaY || 0);
      return;
    }
    if (target?.closest("#attack-preview") || scrollAttackPreview(event) || scrollBoardPeek(event)) return;
    if (typeof event.preventDefault === "function") event.preventDefault();
    const delta = Number(event.deltaY || 0);
    if (Math.abs(delta) < 0.5) return;
    const step = delta < 0 ? 0.12 : -0.12;
    setBoardZoom((state.boardZoom || 1) + step, {
      clientX: event.clientX,
      clientY: event.clientY,
    });
  }, { passive: false });
  $("board-stage").addEventListener("pointerdown", (event) => {
    const stage = $("board-stage");
    const board = $("board");
    const target = event.target instanceof Element ? event.target : null;
    if (event.button !== 0) return;
    if (!target || target.closest("input, select, textarea, label, .board-alert, .board-hint, .battle-surrender, .game-over-overlay, .hero-advice, #attack-preview")) return;
    const boardCell = target.closest(".cell");
    const clickedPiece = target.closest(".piece");
    if (clickedPiece) return;
    if (boardCell && board?.contains(boardCell) && visibleUnitAt(Number(boardCell.dataset.x), Number(boardCell.dataset.y))) return;
    if (isBoardTargetSelectionActive() && boardCell) return;
    const clickedBoardCell = Boolean(board && boardCell && board.contains(boardCell));
    if (!clickedBoardCell && target.closest("button")) return;
    ui.boardDragState = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      lastX: event.clientX,
      lastY: event.clientY,
      panX: Number(state.boardPanX || 0),
      panY: Number(state.boardPanY || 0),
      dragging: false,
      raf: 0,
    };
    if (typeof stage.setPointerCapture === "function") {
      try {
        stage.setPointerCapture(event.pointerId);
      } catch (error) {
        // Ignore browsers that reject capture for synthetic or unsupported pointers.
      }
    }
  });
  $("board-stage").addEventListener("pointermove", (event) => {
    const drag = ui.boardDragState;
    if (!drag || drag.pointerId !== event.pointerId) return;
    drag.lastX = event.clientX;
    drag.lastY = event.clientY;
    if (drag.raf) return;
    const flush = () => {
      drag.raf = 0;
      const dx = Number(drag.lastX || drag.startX) - drag.startX;
      const dy = Number(drag.lastY || drag.startY) - drag.startY;
      if (!drag.dragging && Math.hypot(dx, dy) < 6) return;
      drag.dragging = true;
      ui.boardDragSuppressUntil = Date.now() + 160;
      $("board-stage")?.classList.add("is-dragging");
      const next = clampBoardPan(drag.panX + dx, drag.panY + dy);
      state.boardPanX = next.x;
      state.boardPanY = next.y;
      applyBoardCamera();
      scheduleBoardOverlayRender();
    };
    if (typeof window.requestAnimationFrame === "function") {
      drag.raf = window.requestAnimationFrame(flush);
      return;
    }
    flush();
  });
  const endBoardDrag = (event) => {
    const drag = ui.boardDragState;
    if (!drag || (event && drag.pointerId !== event.pointerId)) return;
    if (drag.raf && typeof window.cancelAnimationFrame === "function") {
      window.cancelAnimationFrame(drag.raf);
      drag.raf = 0;
    }
    if (drag.dragging) {
      const dx = Number(drag.lastX || drag.startX) - drag.startX;
      const dy = Number(drag.lastY || drag.startY) - drag.startY;
      const next = clampBoardPan(drag.panX + dx, drag.panY + dy);
      state.boardPanX = next.x;
      state.boardPanY = next.y;
      applyBoardCamera();
      ui.boardDragSuppressUntil = Date.now() + 160;
    }
    const stage = $("board-stage");
    if (typeof stage.releasePointerCapture === "function") {
      try {
        stage.releasePointerCapture(drag.pointerId);
      } catch (error) {
        // Ignore browsers that reject release for uncaptured pointers.
      }
    }
    stage.classList.remove("is-dragging");
    ui.boardDragState = null;
  };
  $("board-stage").addEventListener("pointerup", endBoardDrag);
  $("board-stage").addEventListener("pointercancel", endBoardDrag);
  window.addEventListener("resize", () => {
    if (state.screen === "autochess" || fitsBattleToStage()) applyBoardCamera();
    scheduleBoardOverlayRender();
  });
  // The HUD, detail rail and response tray can resize the stage without
  // changing the window. Re-fit after layout, preserving the user's zoom.
  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(() => {
      if (!fitsBattleToStage() || !state.battle || !$("board-stage").clientWidth) return;
      applyBoardCamera();
      scheduleBoardOverlayRender();
    }).observe($("board-stage"));
  }
  $("room-battle").addEventListener("click", () => setScreen(state.room?.mode === "autochess" ? "autochess" : "battle"));
  $("return-room-lobby")?.addEventListener("click", () => leaveFinishedBattle());
  $("ai-takeover-toggle")?.addEventListener("click", () => toggleAiTakeover());
  $("ai-hero-style")?.addEventListener("change", (event) => {
    setAiStyles({ heroAiStyle: event.target.value });
  });
  $("ai-army-style")?.addEventListener("change", (event) => {
    setAiStyles({ armyAiStyle: event.target.value });
  });
  $("toggle-battle-console")?.addEventListener("click", () => {
    state.battleConsoleCollapsed = !state.battleConsoleCollapsed;
    renderBattleConsole();
  });
  $("game-over-strategy").addEventListener("click", returnToStrategyCampaign);
  $("game-over-back").addEventListener("click", () => leaveFinishedBattle());
  $("game-over-rematch").addEventListener("click", restartFromGameOver);
  $("game-over-details-toggle")?.addEventListener("click", () => {
    state.gameOverShowDetails = !state.gameOverShowDetails;
    render();
  });
  $("game-over-review")?.addEventListener("click", () => {
    state.gameOverDismissed = true;
    state.battleConsoleCollapsed = false;
    render();
  });
  $("surrender-battle").addEventListener("click", surrenderBattle);
  $("end-turn").addEventListener("click", () => {
    if (tutorialState()?.lesson_id && tutorialState().completed_at) return exitTutorial("skirmish");
    if (isGameOver() && hasBattle() && state.screen === "battle") {
      state.gameOverDismissed = false;
      if (isReplayMode()) leaveReplayMode({ renderAfter: false });
      render();
      return;
    }
    if (!canInteract()) return;
    if (isDamageChoiceMode()) return;
    performAction({ type: "end_turn" });
  });
  $("skip-chain").addEventListener("click", () => {
    if (!canInteract() || !isChainMode() || isDamageChoiceMode() || isRespawnMode()) return;
    performAction({ type: "chain_skip" });
  });
  $("toggle-right-rail")?.addEventListener("click", () => {
    toggleSidebarPanel("logs");
    render();
  });
  document.querySelectorAll("[data-battle-tab]").forEach((button) => {
    button.addEventListener("click", () => {
      const tab = button.getAttribute("data-battle-tab") || "info";
      if (!state.rightRailCollapsed && state.battleDockTab === tab) {
        state.rightRailCollapsed = true;
      } else {
        state.battleDockTab = tab;
        state.rightRailCollapsed = false;
      }
      render();
    });
  });
  document.addEventListener("change", (event) => {
    const target = event.target;
    if (target instanceof HTMLSelectElement && target.matches("[data-heaven-target], [data-heaven-skill]")) {
      state.stagedPayload = { ...(state.stagedPayload || {}),
        heavenTarget: document.querySelector("[data-heaven-target]")?.value,
        heavenSkill: target.matches("[data-heaven-target]") ? null : document.querySelector("[data-heaven-skill]")?.value };
      render();
      return;
    }
    if (!(target instanceof HTMLSelectElement) || !target.matches("[data-agency-target], [data-agency-stat], [data-agency-skill]")) return;
    state.stagedPayload = { ...(state.stagedPayload || {}),
      agencyTarget: document.querySelector("[data-agency-target]")?.value,
      agencyStat: document.querySelector("[data-agency-stat]")?.value,
      agencySkill: target.matches("[data-agency-target]") ? null : document.querySelector("[data-agency-skill]")?.value };
    render();
  });
  document.addEventListener("click", (event) => {
    const target = event.target instanceof Element ? event.target : null;
    if (target?.closest("[data-unit-skill-confirm]")) {
      const action = selectedAction();
      if (!canInteract() || action?.preview?.selection?.mode !== "unit_skill_multi") return;
      const selections = [...document.querySelectorAll("[data-unit-skill-unit]:checked")].map((input) => ({
        unit_id: input.dataset.unitSkillUnit,
        skill_code: [...document.querySelectorAll("[data-unit-skill-code]")].find(
          (select) => select.dataset.unitSkillCode === input.dataset.unitSkillUnit)?.value,
      })).filter((choice) => choice.unit_id && choice.skill_code);
      if (selections.length) performAction({ type: "skill", unit_id: state.selectedUnitId,
        skill_code: action.code, selections });
      return;
    }
    const fusionButton = target?.closest("[data-ancient-fusion-target]");
    if (fusionButton && canInteract() && selectedAction()?.code === "ancient_fusion") {
      performAction({ type: "skill", unit_id: state.selectedUnitId, skill_code: "ancient_fusion",
        target_unit_id: fusionButton.dataset.ancientFusionTarget,
        copied_skill_code: fusionButton.dataset.ancientFusionSkill });
      return;
    }
    const declareButton = target?.closest("[data-unit-skill-declare-target]");
    if (declareButton && canInteract() && selectedAction()?.preview?.selection?.mode === "unit_skill_declare") {
      performAction({ type: "skill", unit_id: state.selectedUnitId,
        skill_code: selectedAction().code,
        target_unit_id: declareButton.dataset.unitSkillDeclareTarget,
        copied_skill_code: declareButton.dataset.unitSkillDeclareCode });
      return;
    }
    if (target?.closest("[data-heaven-select]")) {
      if (selectedAction()?.code !== "heaven_punishment" || !canInteract()) return;
      state.stagedPayload = { ...(state.stagedPayload || {}),
        heavenTarget: document.querySelector("[data-heaven-target]")?.value,
        heavenSkill: document.querySelector("[data-heaven-skill]")?.value };
      render();
      return;
    }
    if (target?.closest("[data-agency-bind]")) {
      const action = selectedAction();
      if (action?.code !== "agency_contract" || !canInteract()) return;
      performAction({ type: "skill", unit_id: state.selectedUnitId, skill_code: action.code,
        target_unit_id: document.querySelector("[data-agency-target]")?.value,
        stat_name: document.querySelector("[data-agency-stat]")?.value,
        copied_skill_code: document.querySelector("[data-agency-skill]")?.value });
      return;
    }
    const mimicButton = target?.closest("[data-mimic-source]");
    if (mimicButton && !mimicButton.disabled && mimicButton.getAttribute("aria-disabled") !== "true") {
      const wrapper = selectedAction();
      const source = wrapper?.preview?.selection?.targets?.find((entry) => entry.unit_id === mimicButton.dataset.mimicSource);
      const entry = source?.skills?.find((skill) => skill.code === mimicButton.dataset.mimicCode);
      if (!entry?.action?.available) return;
      state.mimicChoice = { actorId: state.selectedUnitId, sourceId: source.unit_id, code: entry.code, wrapperCode: wrapper.code };
      state.selectedActionCode = entry.code;
      state.selectedActionSnapshot = null;
      state.stagedPayload = null;
      if (!entry.action.preview?.requires_target && !isChainMode()) {
        performAction({ type: "skill", unit_id: state.selectedUnitId, skill_code: entry.code });
      } else {
        render();
      }
      return;
    }
    const attackVariantButton = target?.closest("[data-attack-variant]");
    if (attackVariantButton) {
      const action = selectedAction();
      if (!action || action.kind !== "attack") return;
      setStagedAttackVariant(attackVariantButton.getAttribute("data-attack-variant") || "");
      render();
      return;
    }
    const patternChoiceButton = target?.closest("[data-pattern-choice]");
    if (patternChoiceButton) {
      const action = selectedAction();
      if (!action || !choicePatternSelection(action)) return;
      setStagedPatternChoice(patternChoiceButton.dataset.patternChoice || "");
      render();
      return;
    }
    const paymentButton = target?.closest("[data-skill-payment]");
    if (paymentButton) {
      if (!canInteract()) return;
      setStagedSkillPaymentCode(paymentButton.dataset.skillPayment);
      render();
      return;
    }
    const statButton = target?.closest("[data-stat-choice]");
    if (statButton) {
      const action = selectedAction();
      if (!action || !statCellSelection(action)) return;
      setStagedStatName(statButton.dataset.statChoice || "");
      render();
      return;
    }
    const optionButton = target?.closest("[data-option-code]");
    if (optionButton) {
      if (optionButton.getAttribute("aria-disabled") === "true") return;
      const action = selectedAction();
      if (!action || !optionSelection(action)) return;
      setStagedOptionCode(optionButton.dataset.optionCode || "");
      render();
      return;
    }
    const directionButton = target?.closest("[data-direction-dx][data-direction-dy]");
    if (directionButton) {
      const action = selectedAction();
      if (!action || !bodyDirectionSelection(action)) return;
      setStagedBodyDirection({
        dx: Number(directionButton.dataset.directionDx),
        dy: Number(directionButton.dataset.directionDy),
      });
      render();
    }
    const unitDirectionButton = target?.closest("[data-unit-direction-dx][data-unit-direction-dy]");
    if (unitDirectionButton) {
      const action = selectedAction();
      if (!action || !unitDirectionSelection(action)) return;
      setStagedUnitDirection({
        dx: Number(unitDirectionButton.dataset.unitDirectionDx),
        dy: Number(unitDirectionButton.dataset.unitDirectionDy),
      });
      render();
    }
    const multiDirectionButton = target?.closest("[data-multi-direction-dx][data-multi-direction-dy]");
    if (multiDirectionButton) {
      const action = selectedAction();
      if (!action || !multiUnitSelection(action)) return;
      setStagedMultiDirection({
        dx: Number(multiDirectionButton.dataset.multiDirectionDx),
        dy: Number(multiDirectionButton.dataset.multiDirectionDy),
      });
      render();
    }
    const directionOnlyButton = target?.closest("[data-direction-only-dx][data-direction-only-dy]");
    if (directionOnlyButton) {
      const action = selectedAction();
      if (!action || !directionOnlySelection(action)) return;
      setStagedDirectionOnly({
        dx: Number(directionOnlyButton.dataset.directionOnlyDx),
        dy: Number(directionOnlyButton.dataset.directionOnlyDy),
      });
      render();
    }
    const cellDirectionButton = target?.closest("[data-cell-direction-dx][data-cell-direction-dy]");
    if (cellDirectionButton) {
      const action = selectedAction();
      if (!action || !cellDirectionSelection(action)) return;
      setStagedCellDirection({
        dx: Number(cellDirectionButton.dataset.cellDirectionDx),
        dy: Number(cellDirectionButton.dataset.cellDirectionDy),
      });
      render();
    }
    const cellDirectionCodeButton = target?.closest("[data-cell-direction-code]");
    if (cellDirectionCodeButton) {
      if (!canInteract()) return;
      setStagedCellDirectionCode(cellDirectionCodeButton.dataset.cellDirectionCode);
      render();
      return;
    }
    const reviveButton = target?.closest("[data-revive-unit-id]");
    if (reviveButton) {
      const action = selectedAction();
      if (!action || !reviveUnitCellSelection(action)) return;
      setStagedReviveUnitId(reviveButton.dataset.reviveUnitId);
      render();
    }
    const unitPathButton = target?.closest("[data-unit-path-target]");
    if (unitPathButton) {
      const action = selectedAction();
      if (!action || !unitPathSelection(action)) return;
      setStagedUnitPathTargetId(unitPathButton.dataset.unitPathTarget);
      render();
    }
    const unitCellsButton = target?.closest("[data-unit-cells-target]");
    if (unitCellsButton) {
      const action = selectedAction();
      if (!action || !unitCellsSelection(action)) return;
      const id = unitCellsButton.dataset.unitCellsTarget;
      const placements = stagedUnitCellsPlacements(action);
      if (placements.some((item) => String(item.id) === String(id))) {
        setStagedUnitCellsPlacements(placements.filter((item) => String(item.id) !== String(id)));
      } else if (placements.length < Number(unitCellsSelection(action).max_targets || 1)) {
        setStagedUnitCellsTargetId(id);
      }
      render();
    }
  });
  document.addEventListener("pointerover", (event) => {
    const target = event.target instanceof Element ? event.target.closest("[data-tooltip]") : null;
    if (!target) return;
    showTooltip(target.getAttribute("data-tooltip"), { x: event.clientX, y: event.clientY });
  });
  document.addEventListener("pointermove", (event) => {
    const target = event.target instanceof Element ? event.target.closest("[data-tooltip]") : null;
    if (!target) return;
    showTooltip(target.getAttribute("data-tooltip"), { x: event.clientX, y: event.clientY });
  });
  document.addEventListener("pointerout", (event) => {
    const target = event.target instanceof Element ? event.target.closest("[data-tooltip]") : null;
    if (!target) return;
    if (ui.tooltipHideHandle) window.clearTimeout(ui.tooltipHideHandle);
    ui.tooltipHideHandle = window.setTimeout(() => {
      hideTooltip();
    }, 40);
  });
  $("complete-targeting").addEventListener("click", () => {
    if (!canCompleteTargetSelection()) return;
    const action = selectedAction();
    if (!action) return;
    if (movePathSelection(action)) {
      const path = stagedMovePath(action);
      const destination = path[path.length - 1];
      if (!destination) return;
      performAction({
        type: "move",
        unit_id: state.selectedUnitId,
        x: destination.x,
        y: destination.y,
        path,
      });
      return;
    }
    if (skillPathSelection(action)) {
      performAction({ type: "skill", unit_id: state.selectedUnitId,
        skill_code: action.code, cells: stagedSkillPath(action) });
      return;
    }
    if (unitPathSelection(action)) {
      performAction({ type: "skill", unit_id: state.selectedUnitId,
        skill_code: action.code, target_unit_id: stagedUnitPathTargetId(action),
        path: stagedUnitPath(action) });
      return;
    }
    if (isChainMode()) {
      if (action.code === "backstep_shot") {
        const retreatCell = stagedBackstepRetreatCell(action);
        if (!retreatCell) return;
        const payload = {
          type: "chain_react",
          unit_id: state.selectedUnitId,
          action_code: action.code,
          x: retreatCell.x,
          y: retreatCell.y,
        };
        const targetUnitId = stagedBackstepTargetId(action);
        if (targetUnitId) payload.target_unit_id = targetUnitId;
        performAction(payload);
        return;
      }
      const payload = {
        type: "chain_react",
        unit_id: state.selectedUnitId,
        action_code: action.code,
      };
      if (state.stagedPayload?.chainTarget) {
        Object.assign(payload, state.stagedPayload.chainTarget);
      } else if (patternSelection(action)) {
        payload.cells = stagedPatternCells(action);
        if (choicePatternSelection(action)) payload.choice_code = stagedPatternChoiceCode(action);
      } else if (multiUnitSelection(action)) {
        payload.target_unit_ids = stagedMultiTargetIds(action);
        if (multiUnitSelection(action).directions?.length) payload.direction = stagedMultiDirection(action);
        if (action.code === "floating_cannon_cover") {
          payload.target_unit_id = payload.target_unit_ids[0];
          payload.cannon_unit_id = payload.target_unit_ids[1];
        }
      } else if (statCellSelection(action)) {
        payload.stat_name = stagedStatName(action);
        payload.cells = stagedStatCells(action);
      } else if (optionSelection(action)) {
        payload.option_code = stagedOptionCode(action);
        if (optionSelection(action).requires_unit) payload.target_unit_id = stagedOptionTargetId(action);
      } else if (bodyDirectionSelection(action)) {
        payload.cells = stagedBodyCells(action);
        payload.direction = stagedBodyDirection(action);
      }
      performAction(payload);
      return;
    }
    if (action.kind === "attack" && patternSelection(action)) {
      performAction({
        type: "attack",
        unit_id: state.selectedUnitId,
        cells: stagedPatternCells(action),
        ...stagedAttackActionPayload(action),
      });
      return;
    }
    if (action.kind === "move" && patternSelection(action)) {
      const [source, destination] = stagedPatternCells(action);
      if (!source || !destination) return;
      performAction({ type: "move", unit_id: state.selectedUnitId,
        source_cell: [source], x: destination.x, y: destination.y });
      return;
    }
    const payload = {
      type: "skill",
      unit_id: state.selectedUnitId,
      skill_code: action.code,
    };
    const paymentCode = stagedSkillPaymentCode(action);
    if (paymentCode) payload.payment_code = paymentCode;
    if (patternSelection(action)) {
      payload.cells = stagedPatternCells(action);
      if (choicePatternSelection(action)) payload.choice_code = stagedPatternChoiceCode(action);
      if (action.code === "heaven_punishment") {
        payload.target_unit_id = state.stagedPayload?.heavenTarget;
        payload.disabled_skill_code = state.stagedPayload?.heavenSkill;
      }
    } else if (multiUnitSelection(action)) {
      payload.target_unit_ids = stagedMultiTargetIds(action);
      if (multiUnitSelection(action).directions?.length) payload.direction = stagedMultiDirection(action);
    } else if (unitCellsSelection(action)) {
      payload.placements = stagedUnitCellsPlacements(action);
    } else if (crowFormationSelection(action)) {
      payload.target_unit_id = stagedCrowFormationTargetId(action);
      payload.raven_ids = stagedCrowFormationRavenIds(action);
    } else if (unitDirectionSelection(action)) {
      payload.target_unit_id = stagedUnitDirectionTargetId(action);
      payload.direction = stagedUnitDirection(action);
    } else if (directionOnlySelection(action)) {
      payload.direction = stagedDirectionOnly(action);
    } else if (cellDirectionSelection(action)) {
      const cell = stagedCellDirectionCell(action);
      payload.x = cell.x;
      payload.y = cell.y;
      const choiceCode = stagedCellDirectionCode(action);
      if (choiceCode) payload.choice_code = choiceCode;
      else payload.direction = stagedCellDirection(action);
    } else if (statCellSelection(action)) {
      payload.stat_name = stagedStatName(action);
      payload.cells = stagedStatCells(action);
    } else if (optionSelection(action)) {
      payload.option_code = stagedOptionCode(action);
      if (optionSelection(action).requires_unit) payload.target_unit_id = stagedOptionTargetId(action);
    } else if (bodyDirectionSelection(action)) {
      payload.cells = stagedBodyCells(action);
      payload.direction = stagedBodyDirection(action);
    } else if (reviveUnitCellSelection(action)) {
      const cell = stagedReviveCell(action);
      payload[action.preview?.selection?.mode === "unit_cell"
        ? (action.preview.selection.target_key || "target_unit_id") : "revive_unit_id"] = stagedReviveUnitId(action);
      payload.x = cell.x;
      payload.y = cell.y;
    }
    performAction(payload);
  });
  $("cancel-targeting").addEventListener("click", () => {
    if (!hasCancelableTargetSelection()) return;
    clearActionSelection();
    render();
  });
  $("board").addEventListener("pointermove", (event) => {
    if (event.pointerType === "touch" && state.selectedActionCode) return;
    const target = event.target instanceof Element ? event.target : null;
    const cell = target?.closest(".cell-effects") ? null : target?.closest(".cell");
    if (!cell || !$("board").contains(cell)) {
      if (state.hoveredUnitId || state.hoverPointer) {
        setBoardHover(null);
        renderHoverCard();
      }
      return;
    }
    setBoardHover(cell, { x: event.clientX, y: event.clientY });
    renderHoverCard();
  });
  $("board").addEventListener("pointerleave", (event) => {
    if (event.pointerType === "touch" && state.selectedActionCode) return;
    const pointer = state.hoverPointer;
    if (pointer) {
      const hit = document.elementFromPoint(event.clientX ?? pointer.x, event.clientY ?? pointer.y);
      if (hit instanceof Element && hit.closest("#board, #board-world, #board-pieces")) return;
    }
    setBoardHover(null);
    renderHoverCard();
  });
  $("board").addEventListener("click", (event) => {
    if (Date.now() < ui.boardDragSuppressUntil) return;
    const target = event.target instanceof Element ? event.target : null;
    const cell = target?.closest(".cell");
    if (!cell || !$("board").contains(cell)) return;
    const x = Number(cell.dataset.x);
    const y = Number(cell.dataset.y);
    onBoardClick(x, y, activeOccupantAt(x, y));
  });
  $("board-world")?.addEventListener("click", (event) => {
    if (Date.now() < ui.boardDragSuppressUntil) return;
    const target = event.target instanceof Element ? event.target : null;
    if (target?.closest(".cell")) return;
    const piece = target?.closest(".board-piece");
    if (!piece || !$("board-pieces")?.contains(piece)) return;
    const x = Number(piece.dataset.x);
    const y = Number(piece.dataset.y);
    const occupant = unitById(piece.dataset.unitId || "") || activeOccupantAt(x, y);
    onBoardClick(x, y, occupant);
  });
  $("board-world")?.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const piece = event.target?.closest?.(".board-piece[role=button]");
    if (!piece || !$("board-pieces")?.contains(piece)) return;
    event.preventDefault();
    onBoardClick(Number(piece.dataset.x), Number(piece.dataset.y), unitById(piece.dataset.unitId || ""));
  });
  $("board").addEventListener("keydown", (event) => {
    const cell = event.target?.closest?.(".cell");
    if (!cell) return;
    const direction = {
      ArrowLeft: [-1, 0],
      ArrowRight: [1, 0],
      ArrowUp: [0, -1],
      ArrowDown: [0, 1],
    }[event.key];
    if (!direction) return;
    const nextX = Number(cell.dataset.x) + direction[0];
    const nextY = Number(cell.dataset.y) + direction[1];
    const next = $("board").querySelector(`.cell[data-x="${nextX}"][data-y="${nextY}"]`);
    if (!next) return;
    event.preventDefault();
    next.focus();
  });
  window.addEventListener("hashchange", () => {
    syncScreen({ preferBattle: Boolean(state.battle) });
    render();
  });
}

export function fallbackRoomModes() {
  return [
    {
      code: "classic",
      name: "标准选将",
      description: "每位玩家自选武将，可组队或自由混战。开局按各自首将排出玩家行动顺序。",
    },
    {
      code: "random",
      name: "随机选人",
      description: "无需手动选将，开局后随机分配武将，使用更大的战场与随机出生，并按能力值决定先手。",
    },
    {
      code: "bp",
      name: "BP模式",
      description: "各玩家独立禁选。标准模式逐轮抽等级，沙盒模式从本局武将池中禁选。",
    },
    {
      code: "autochess",
      name: "自走棋",
      description: "8 人经营阵容、自动战斗，最后存活者获胜。",
    },
  ];
}

export function boardBasePixels(boardState = state.battle?.board) {
  if (!boardState) return 880;
  if (state.room?.mode === "bp") {
    const stage = $("board-stage");
    if (stage?.clientWidth && stage.clientHeight) {
      // 初次进入时尽量看到全场，小窗仍给每格留出可点的面积。
      const area = stage.parentElement?.clientWidth && stage.parentElement.clientHeight ? stage.parentElement : stage;
      const cell = Math.min((area.clientWidth - 42) / boardState.width, (area.clientHeight - 42) / boardState.height);
      return Math.max(54, Math.min(98, cell)) * boardState.width;
    }
  }
  const maxDim = Math.max(Number(boardState.width || 0), Number(boardState.height || 0), 1);
  if (maxDim <= 8) return 1080;
  if (maxDim <= 10) return Math.max(920, maxDim * 96);
  return Math.max(980, maxDim * 84);
}

export function clampBoardZoom(value) {
  return Math.max(0.45, Math.min(1.85, Math.round(Number(value || 1) * 100) / 100));
}

function adjustBoardZoom(delta) {
  setBoardZoom((state.boardZoom || 1) + Number(delta || 0));
}

function fitsBattleToStage() {
  // 100% is a view of the whole map, including two-seat classic/random games.
  return state.screen === "battle";
}

// Account for a possible response at the same scale even before it opens.
// Do not shrink a tiny board just to reserve an empty column.
function responseLane(stage) {
  const row = stage?.parentElement;
  if (!row?.clientWidth || !fitsBattleToStage() || !window.matchMedia) return 0;
  const style = getComputedStyle(stage);
  if (parseFloat(style.getPropertyValue("--portrait-response-min"))) return 0;
  const left = !state.rightRailCollapsed && window.matchMedia("(min-width:1180px)").matches;
  const compact = window.matchMedia("(max-width:1000px), (max-height:660px)").matches;
  const minimum = compact ? (left ? 276 : 292) : 284;
  if (row.clientWidth - minimum < Math.min(400, row.clientHeight - 12)) return 0;
  return left ? -minimum : minimum;
}

// Use the same fit above the response tray and above the ordinary controls.
// On very short screens prefer a larger playable board outside the chain.
function portraitBoardHeight(stage) {
  if (!stage.parentElement) return null;
  const tray = parseFloat(getComputedStyle(stage).getPropertyValue("--portrait-response-min"));
  if (!tray) return null;
  const total = stage.parentElement.clientHeight;
  const preferred = Math.max(total - 384, Math.min(stage.clientWidth + 16, total - tray - 4));
  return Math.min(stage.clientHeight, stage.clientWidth > 600 ? preferred : Math.max(preferred, stage.clientWidth * .84));
}

function cameraScale() {
  const zoom = clampBoardZoom(state.boardZoom);
  if (fitsBattleToStage()) {
    const stage = $("board-stage");
    const board = $("board");
    if (stage?.clientWidth > 24 && stage.clientHeight > 24 && board?.offsetWidth && board.offsetHeight) {
      const height = portraitBoardHeight(stage) ?? stage.clientHeight;
      const lane = responseLane(stage);
      const width = lane ? Math.min(stage.clientWidth, stage.parentElement.clientWidth - Math.abs(lane)) : stage.clientWidth;
      return zoom * Math.min(1, (width - 24) / board.offsetWidth, (height - 24) / board.offsetHeight);
    }
  }
  if (state.screen !== "autochess") return zoom;
  const stage = document.querySelector(".autochess-board-stage");
  const board = document.querySelector(".autochess-battle-board");
  if (!stage?.clientWidth || !board?.offsetWidth || !board.offsetHeight) return zoom;
  // 格子和特效共用 world 坐标系，适配只作用于最终显示比例。
  return zoom * Math.max(.4, Math.min(1.45, (stage.clientWidth - 30) / board.offsetWidth,
    (stage.clientHeight - 32) / board.offsetHeight));
}

function clampBoardPan(x, y, zoom = cameraScale()) {
  const stage = state.screen === "autochess" ? document.querySelector(".autochess-board-stage") : $("board-stage");
  const board = state.screen === "autochess" ? document.querySelector(".autochess-battle-board") : $("board");
  const rawX = Number(x || 0);
  const rawY = Number(y || 0);
  if (!stage || !board) return { x: rawX, y: rawY };
  const stageWidth = Number(stage.clientWidth || 0);
  const stageHeight = Number(stage.clientHeight || 0);
  const boardWidth = Number(board.offsetWidth || 0);
  const boardHeight = Number(board.offsetHeight || 0);
  if (stageWidth < 1 || stageHeight < 1 || boardWidth < 1 || boardHeight < 1) {
    return { x: rawX, y: rawY };
  }
  const visualWidth = boardWidth * zoom;
  const visualHeight = boardHeight * zoom;
  if (fitsBattleToStage()) {
    // Keep a fitted board in view. When zoomed in, allow panning to either
    // edge, but never leave just one column of the battlefield on screen.
    const limitX = Math.abs(stageWidth - visualWidth - 24) / 2;
    const limitY = Math.abs(stageHeight - visualHeight - 24) / 2;
    const origin = responseLane(stage) ? battleCameraX(0, zoom) : 0;
    return {
      x: Math.max(-limitX - origin, Math.min(limitX - origin, rawX)),
      y: Math.max(-limitY, Math.min(limitY, rawY)),
    };
  }
  const pad = 64;
  const limitX = Math.max(pad, (visualWidth + stageWidth) / 2 - pad);
  const limitY = Math.max(pad, (visualHeight + stageHeight) / 2 - pad);
  return {
    x: Math.max(-limitX, Math.min(limitX, rawX)),
    y: Math.max(-limitY, Math.min(limitY, rawY)),
  };
}

// Use the same center as the unobstructed battlefield. Fit inside both
// panels without adding a temporary layout correction to the user's pan.
function battleCameraX(x, zoom) {
  if (state.screen !== "battle") return x;
  const stage = $("board-stage");
  const row = $("battle-stage-row");
  const board = $("board");
  if (!stage || !row || !board) return x;
  const bounds = stage.getBoundingClientRect();
  const lane = responseLane(stage);
  if (!lane && !state.battle?.pending_chain && state.rightRailCollapsed) return x;
  const spare = (bounds.width - board.offsetWidth * zoom - 24) / 2;
  const area = row.getBoundingClientRect();
  const details = !state.rightRailCollapsed && window.matchMedia?.("(min-width:1180px)").matches
    ? $("battle-right-rail")?.querySelector(".battle-dock__body")?.offsetWidth || 0 : 0;
  if (lane && spare >= -.5) {
    const half = board.offsetWidth * zoom / 2 + 12;
    const center = (area.left + area.right) / 2;
    const left = Math.max(bounds.left, area.left - Math.min(lane,0)) + half;
    const right = Math.min(bounds.right, area.right - Math.max(lane,0)) - half;
    const target = Math.max(left, Math.min(right, center + details/2));
    return target - (bounds.left + bounds.right) / 2 + x;
  }
  if (!(spare > 0)) return x;
  const inset = (area.left + area.right + details - bounds.left - bounds.right) / 2;
  return Math.max(-spare, Math.min(spare, x + inset));
}

// In portrait the area below the board can host the wheel, the response
// panel or the playback strip. Anchor the grid to the same upper square in
// all three states, without saving a temporary offset as the player's pan.
function battleCameraY(y, zoom) {
  if (!fitsBattleToStage()) return y;
  const stage = $("board-stage");
  const board = $("board");
  if (!stage || !board) return y;
  const frame = portraitBoardHeight(stage);
  if (!frame) {
    stage.style.removeProperty("--playback-room");
    return y;
  }
  const height = stage.clientHeight;
  const size = board.offsetHeight * zoom;
  const spare = (height - size - 24) / 2;
  const inset = (height - frame) / 2;
  const offset = spare > 0 ? Math.max(-spare, Math.min(spare, y - inset)) : y;
  const bottom = (height + size) / 2 + offset;
  const top = bottom + 120 < height ? Math.ceil(bottom + 17) : 10;
  stage.style.setProperty("--playback-top", top + "px");
  stage.style.setProperty("--playback-room", Math.max(0, height - top - 6) + "px");
  stage.style.setProperty("--hint-top", bottom + 80 < height ? Math.ceil(bottom + 12) + "px" : "12px");
  return offset;
}

export function applyBoardCamera() {
  const world = state.screen === "autochess" ? document.querySelector(".autochess-board-world") : $("board-world") || $("board");
  if (!world) return;
  const zoom = cameraScale();
  const pan = clampBoardPan(state.boardPanX, state.boardPanY, zoom);
  if (state.screen !== "battle" || !state.battle?.pending_chain) {
    state.boardPanX = pan.x;
    state.boardPanY = pan.y;
  }
  const x = battleCameraX(pan.x, zoom);
  const y = battleCameraY(pan.y, zoom);
  world.style.transform = `translate3d(${x}px, ${y}px, 0) scale(${zoom})`;
  if (fitsBattleToStage()) {
    // Sizes inside the transformed grid, in screen pixels. Keep labels
    // legible at fit while leaving the camera and hit geometry unchanged.
    world.style.setProperty?.("--map-px", (1 / Math.max(.01, zoom)) + "px");
  }
  positionCombatCues(state.screen === "autochess" ? "chess-readouts" : "battle-readouts");
  positionUnitStatuses();
}

export function setBoardZoom(nextZoom, anchor = null) {
  const board = state.screen === "autochess" ? document.querySelector(".autochess-battle-board") : $("board");
  const boardRect = board?.getBoundingClientRect?.() || null;
  const previousZoom = clampBoardZoom(state.boardZoom);
  const targetZoom = clampBoardZoom(nextZoom);
  if (Math.abs(targetZoom - previousZoom) < 0.001) return;
  let anchorRatioX = null;
  let anchorRatioY = null;
  let anchorClientX = 0;
  let anchorClientY = 0;
  if (anchor && boardRect && boardRect.width > 0 && boardRect.height > 0) {
    anchorClientX = Number(anchor.clientX || 0);
    anchorClientY = Number(anchor.clientY || 0);
    anchorRatioX = Math.max(0, Math.min(1, (anchorClientX - boardRect.left) / boardRect.width));
    anchorRatioY = Math.max(0, Math.min(1, (anchorClientY - boardRect.top) / boardRect.height));
  }
  state.boardZoom = targetZoom;
  renderBoardZoomControls();
  applyBoardCamera();
  if (anchorRatioX != null && anchorRatioY != null && board) {
    const nextBoardRect = board.getBoundingClientRect?.();
    if (nextBoardRect?.width > 0 && nextBoardRect?.height > 0) {
      const desiredLeft = nextBoardRect.left + (nextBoardRect.width * anchorRatioX);
      const desiredTop = nextBoardRect.top + (nextBoardRect.height * anchorRatioY);
      const next = clampBoardPan(
        Number(state.boardPanX || 0) - (desiredLeft - anchorClientX),
        Number(state.boardPanY || 0) - (desiredTop - anchorClientY),
      );
      state.boardPanX = next.x;
      state.boardPanY = next.y;
      applyBoardCamera();
    }
  }
  scheduleBoardOverlayRender();
}

export function resetBoardZoom() {
  state.boardPanX = 0;
  state.boardPanY = 0;
  applyBoardCamera();
  if (Math.abs(clampBoardZoom(state.boardZoom) - 1) < 0.001) {
    scheduleBoardOverlayRender();
    return;
  }
  setBoardZoom(1);
}

export function renderBattleConsole() {
  const bar = $("battle-console");
  const toggle = $("toggle-battle-console");
  if (!bar || !toggle) return;
  const collapsed = Boolean(state.battleConsoleCollapsed);
  bar.classList.toggle("is-collapsed", collapsed);
  toggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
  toggle.textContent = collapsed ? "展开控制" : "收起控制";
  toggle.title = collapsed ? "展开回放与缩放控制" : "收起回放与缩放控制";
}

export function renderBoardZoomControls() {
  const wrap = $("board-zoom-controls");
  const value = $("board-zoom-value");
  const zoomOut = $("board-zoom-out");
  const zoomReset = $("board-zoom-reset");
  const zoomIn = $("board-zoom-in");
  if (!wrap || !value || !zoomOut || !zoomReset || !zoomIn) return;
  const visible = Boolean(state.battle);
  wrap.classList.toggle("hidden", !visible);
  const focus = $("bp-focus");
  if (focus) {
    focus.classList.toggle("hidden", !visible || !["bp","random","classic"].includes(state.room?.mode)
      || !!state.room?.tutorial?.lesson_id || !!state.room?.practice || isGameOver());
    focus.textContent = state.boardZoom > 1 ? "回到全景" : "聚焦武将";
  }
  if (!visible) return;
  const zoom = clampBoardZoom(state.boardZoom);
  state.boardZoom = zoom;
  value.textContent = `${Math.round(zoom * 100)}%`;
  zoomOut.disabled = zoom <= 0.46;
  zoomIn.disabled = zoom >= 1.84;
  zoomReset.disabled = Math.abs(zoom - 1) < 0.01 && !state.boardPanX && !state.boardPanY;
  const speed = $("sim-speed");
  if (speed && document.activeElement !== speed) {
    const current = String(Number(state.room?.simulation?.speed ?? 1));
    if ([...speed.options].some((option) => option.value === current)) speed.value = current;
    speed.disabled = !state.room?.viewer_is_host;
  }
}

export function renderConnectionAndTurnState() {
  // 大厅里每个席位卡自己会写在线与准备状态，不再另立一块汇总；这里只剩战场那份。
  const battlePanel = $("battle-connection-summary");
  const timerPanel = $("battle-turn-timer");
  const panels = [battlePanel].filter(Boolean);
  panels.forEach((panel) => { panel.innerHTML = ""; });
  if (!state.room) {
    if (battlePanel) battlePanel.classList.add("hidden");
    if (timerPanel) timerPanel.classList.add("hidden");
    return;
  }
  const humanSeats = (state.room.seats || []).filter((seat) => seat.is_human);
  panels.forEach((panel) => {
    panel.classList.toggle("hidden", humanSeats.length === 0);
    humanSeats.forEach((seat) => {
      const item = document.createElement("span");
      const status = String(seat.connection_status || "offline");
      item.className = `connection-seat is-${status}`;
      item.textContent = `${seat.name || `席位 ${seat.player_id}`}：${connectionStatusLabel(status)} · ${readyStateLabel(seat)}`;
      panel.append(item);
    });
    if (state.connectionLostAt) {
      const warning = document.createElement("strong");
      warning.textContent = "当前浏览器连接中断，正在保留原席位并自动重连。";
      panel.append(warning);
    }
  });
  if (!timerPanel) return;
  const timer = state.room.turn_timer || {};
  const remaining = Number(timer.remaining_seconds);
  const visible = Boolean(state.battle && timer.enabled && Number.isFinite(remaining));
  timerPanel.classList.toggle("hidden", !visible);
  timerPanel.classList.toggle("is-urgent", visible && remaining <= 30 && remaining > 10);
  timerPanel.classList.toggle("is-critical", visible && remaining <= 10);
  if (!visible) {
    timerPanel.textContent = state.room?.experience_kind === "tutorial" ? "教学模式不启用强制倒计时。" : "";
    return;
  }
  const promptLabel = ({turn: "回合操作", chain: "连锁响应", respawn: "复活落点"})[timer.prompt_kind] || "当前操作";
  const ownerLabel = Number(timer.prompt_seat_id) === Number(viewerPlayerId()) ? "你的" : `席位 ${timer.prompt_seat_id} 的`;
  timerPanel.textContent = `${ownerLabel}${promptLabel}：${Math.max(0, remaining)} 秒`;
  const clock = $("turn-clock");
  if (clock) {
    const label = timer.prompt_kind === "chain" ? "响应" : timer.prompt_kind === "respawn" ? "落点"
      : Number(timer.prompt_seat_id) === Number(viewerPlayerId()) ? "你" : "剩余";
    clock.textContent = label + " " + Math.max(0, remaining) + " 秒";
    clock.title = timerPanel.textContent;
  }
}

// 选将和详情：点遮罩或 Esc 可关。房间设置和自动配置只能点取消或确定关闭。
function bindRoomLobbyDialogs() {
  $("open-room-setup")?.addEventListener("click", openRoomSetup);
  $("fill-empty-ai")?.addEventListener("click", () => { void fillEmptySeatsWithAi(); });
  $("room-setup-cancel")?.addEventListener("click", closeRoomSetup);
  $("room-setup-confirm")?.addEventListener("click", confirmRoomSetup);
  $("room-mode-select")?.addEventListener("change", (event) => {
    updateRoomSetupDraft("mode", event.target.value);
    if (event.target.value === "classic" && state.roomSetupDraft) {
      state.roomSetupDraft.heroLimitEnabled = state.roomSetupDraft.classicTeamSize === "seat";
    }
    renderRoomSetupDialog();
  });
  $("room-seat-count-input")?.addEventListener("input", (event) => {
    updateRoomSetupDraft("seatCount", event.target.value);
    if (["bp", "classic", "random"].includes(state.roomSetupDraft?.mode)) renderRoomSetupDialog();
  });
  $("classic-team-size-select")?.addEventListener("change", (event) => {
    if (!state.roomSetupDraft) return;
    updateRoomSetupDraft("classicTeamSize", event.target.value);
    state.roomSetupDraft.heroLimitEnabled = event.target.value === "seat";
    renderRoomSetupDialog();
  });
  $("random-roster-size-input")?.addEventListener("input", (event) => {
    const normalized = sanitizeRandomRosterSizeInput(event.target.value);
    event.target.value = normalized;
    updateRoomSetupDraft("randomRosterSize", normalized);
    renderRoomSetupDialog();
  });
  $("bp-team-size-select")?.addEventListener("change", (event) => {
    updateRoomSetupDraft("bpTeamSize", event.target.value);
    const size = Number(event.target.value) === 5 ? 5 : 3;
    updateRoomSetupDraft("bpLevelCap", String(state.roomSetupDraft?.bpLevelCaps?.[size] || size * 5));
    renderRoomSetupDialog();
  });
  $("bp-level-cap-input")?.addEventListener("input", (event) => {
    updateRoomSetupDraft("bpLevelCap", event.target.value);
    if (state.roomSetupDraft) state.roomSetupDraft.bpLevelCaps[Number(state.roomSetupDraft.bpTeamSize)] = event.target.value;
  });
  $("bp-show-win-count")?.addEventListener("change", (event) => {
    if (state.roomSetupDraft) state.roomSetupDraft.bpShowWinCount = Boolean(event.target.checked);
  });
  $("bp-format-select")?.addEventListener("change", (event) => {
    updateRoomSetupDraft("bpFormat", event.target.value);
    renderRoomSetupDialog();
  });
  $("bp-tier-rounds-input")?.addEventListener("input", (event) => {
    updateRoomSetupDraft("bpTierRounds", event.target.value);
  });
  $("bp-rule-mode")?.addEventListener("change", (event) => {
    updateRoomSetupDraft("bpRuleMode", event.target.value);
    renderRoomSetupDialog();
  });
  $("bp-fixed-rule")?.addEventListener("change", (event) => {
    updateRoomSetupDraft("bpFixedRule", event.target.value);
  });
  $("bp-rule-pool")?.addEventListener("click", (event) => {
    const chip = event.target.closest("[data-rule]");
    if (!chip || !state.roomSetupDraft) return;
    const code = chip.dataset.rule;
    const pool = new Set(state.roomSetupDraft.bpRulePool || []);
    if (pool.has(code)) pool.delete(code);
    else pool.add(code);
    state.roomSetupDraft.bpRulePool = [...pool];
    renderRoomSetupDialog();
  });
  $("library-hero-search")?.addEventListener("input", (event) => {
    state.libraryHeroQuery = event.target.value;
    render();
  });
  $("library-level")?.addEventListener("change", (event) => {
    state.libraryLevel = event.target.value;
    render();
  });
  $("library-sort")?.addEventListener("change", (event) => {
    state.librarySort = event.target.value;
    render();
  });
  $("library-sort-dir")?.addEventListener("click", () => {
    state.librarySortDir = state.librarySortDir === "desc" ? "asc" : "desc";
    render();
  });
  $("bp-tier-pool")?.addEventListener("click", (event) => {
    const chip = event.target.closest("[data-level]");
    if (!chip || !state.roomSetupDraft) return;
    const level = Number(chip.dataset.level);
    const pool = new Set((state.roomSetupDraft.bpTierPool || []).map(Number));
    if (pool.has(level)) pool.delete(level);
    else pool.add(level);
    state.roomSetupDraft.bpTierPool = [...pool].sort((left, right) => left - right);
    renderRoomSetupDialog();
  });
  $("room-hero-limit-enabled")?.addEventListener("change", (event) => {
    if (!state.roomSetupDraft) return;
    state.roomSetupDraft.heroLimitEnabled = Boolean(event.target.checked);
    if (state.roomSetupDraft.heroLimitEnabled && !Number(state.roomSetupDraft.heroLimit)) {
      state.roomSetupDraft.heroLimit = "5";
    }
    renderRoomSetupDialog();
  });
  $("room-army-enabled")?.addEventListener("change", (event) => {
    if (state.roomSetupDraft) state.roomSetupDraft.armyEnabled = Boolean(event.target.checked);
  });
  $("room-hero-limit-input")?.addEventListener("input", (event) => {
    const raw = Number.parseInt(event.target.value, 10);
    const normalized = Number.isFinite(raw) ? String(Math.max(1, Math.min(20, raw))) : "1";
    event.target.value = normalized;
    updateRoomSetupDraft("heroLimit", normalized);
  });
  $("room-turn-timeout-select")?.addEventListener("change", (event) => {
    updateRoomSetupDraft("turnTimeout", event.target.value);
  });
  $("room-chess-prep-select")?.addEventListener("change", (event) => {
    updateRoomSetupDraft("chessPrep", event.target.value);
  });
  $("room-board-width-input")?.addEventListener("input", (event) => {
    updateRoomSetupDraft("boardWidth", event.target.value);
  });
  $("room-board-height-input")?.addEventListener("input", (event) => {
    updateRoomSetupDraft("boardHeight", event.target.value);
  });
  $("auto-configure-room")?.addEventListener("click", openAutoConfigure);
  $("add-seat")?.addEventListener("click", () => {
    if (!state.room) return;
    setRoomSeatCount(Number(state.room.seat_count || 2) + 1);
  });
  $("auto-configure-cancel")?.addEventListener("click", closeAutoConfigure);
  $("auto-configure-confirm")?.addEventListener("click", confirmAutoConfigure);
  for (const method of ["team", "count", "points"]) {
    $(`auto-configure-method-${method}`)?.addEventListener("change", () => {
      updateAutoConfigureDraft("method", method);
      renderAutoConfigureDialog();
    });
  }
  $("auto-configure-count-input")?.addEventListener("input", (event) => {
    updateAutoConfigureDraft("count", event.target.value);
  });
  $("auto-configure-points-input")?.addEventListener("input", (event) => {
    updateAutoConfigureDraft("points", event.target.value);
  });
  $("auto-configure-allow-duplicates")?.addEventListener("change", (event) => {
    updateAutoConfigureDraft("allowDuplicates", Boolean(event.target.checked));
  });

  $("hero-picker-close")?.addEventListener("click", closeHeroPicker);
  $("hero-search")?.addEventListener("input", (event) => {
    state.heroSearchQuery = String(event.target.value || "");
    renderHeroPicker();
  });
  $("hero-sort")?.addEventListener("change", (event) => {
    state.heroSortKey = String(event.target.value || "name");
    renderHeroPicker();
  });
  $("hero-sort-order")?.addEventListener("click", () => {
    state.heroSortDesc = !state.heroSortDesc;
    renderHeroPicker();
  });
  $("hero-detail-close")?.addEventListener("click", closeHeroDetail);

  const backdrops = [
    ["hero-picker", closeHeroPicker],
    ["hero-detail", closeHeroDetail],
  ];
  backdrops.forEach(([id, close]) => {
    $(id)?.addEventListener("click", (event) => {
      if (event.target === $(id)) close();
    });
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    const open = backdrops.filter(([id]) => !$(id)?.classList.contains("hidden"));
    if (!open.length) return;
    event.stopPropagation();
    open[open.length - 1][1]();
  }, true);
}

function createSeatSelect(seat, label, datasetKey, options, value, onChange) {
  const field = document.createElement("label");
  field.className = "seat-control";
  const caption = document.createElement("span");
  caption.textContent = label;
  const select = document.createElement("select");
  select.className = "select";
  select.dataset[datasetKey] = String(seat.player_id);
  options.forEach(([optionValue, optionLabel]) => {
    const option = document.createElement("option");
    option.value = optionValue;
    option.textContent = optionLabel;
    if (optionValue === String(value)) option.selected = true;
    select.append(option);
  });
  select.addEventListener("change", (event) => {
    if (typeof event.target.blur === "function") event.target.blur();
    onChange(event.target.value);
  });
  field.append(caption, select);
  field.selectEl = select;
  return field;
}

/**
 * 阵容标签。
 *
 * 席位上只写名字：这一层要回答的是"这个席位带了谁"，不是"他们各自有多强"。
 * 点名字看详情，点叉去掉一个，同一个武将选了多个就在名字后缀上数量。
 */
function createSeatHeroTag(seat, entry, { showRemove = false, removeDisabled = false } = {}) {
  const tag = document.createElement("span");
  tag.className = "hero-tag";
  tag.dataset.heroCode = entry.code;
  const open = document.createElement("button");
  open.type = "button";
  open.className = "hero-tag__name";
  open.textContent = entry.count > 1 ? `${entry.name} x${entry.count}` : entry.name;
  open.addEventListener("click", () => openHeroDetail(entry.code));
  tag.append(open);
  if (!showRemove) return tag;
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "hero-tag__remove";
  remove.textContent = "x";
  remove.disabled = removeDisabled;
  remove.setAttribute("aria-label", `移除 ${entry.name}`);
  remove.addEventListener("click", () => {
    if (remove.disabled) return;
    selectRoomHero(entry.code, -1, seat.player_id);
  });
  tag.append(remove);
  return tag;
}

function createSeatCard(seat) {
  const card = document.createElement("article");
  const isViewer = seat.player_id === state.room.viewer_player_id;
  const locked = isSeatLocked(seat);
  const manageRoster = canManageSeatRoster(seat);
  const entries = seatHeroEntries(seat);
  const showReady = Boolean(seat.ready || seat.is_ai);
  card.className = `seat-card${isViewer ? " is-viewer" : ""}${seat.occupied ? "" : " is-empty"}${showReady ? " is-ready" : ""}`;
  card.dataset.seatId = String(seat.player_id);

  const title = document.createElement("div");
  title.className = "seat-block seat-block--title";
  const head = document.createElement("div");
  head.className = "seat-head";
  const name = document.createElement("strong");
  name.className = "seat-name";
  name.textContent = seat.occupied && seat.name ? seat.name : `席位 ${seat.player_id}`;
  head.append(name);
  if (state.room.mode !== "autochess") {
    const team = document.createElement("span");
    team.className = `seat-badge seat-team team-${seat.team_id}`;
    team.textContent = `${seat.team_name || battleTeamLabel(seat.team_id)} · 席位 ${seat.player_id}`;
    head.append(team);
  }
  if (isViewer) card.dataset.viewerSeat = "true";
  title.append(head);
  card.append(title);

  const roster = document.createElement("div");
  roster.className = "seat-block seat-block--roster seat-roster";
  if (isRandomRoomMode()) {
    const quota = document.createElement("span");
    quota.className = "seat-roster__note";
    quota.textContent = `随机 ${Number(seat.random_quota || 0)} 名武将`;
    roster.append(quota);
  } else if (state.room.mode === "bp" && state.room.status === "lobby") {
    const note = document.createElement("span");
    note.className = "seat-roster__note";
    const bp = state.room.bp || {};
    note.textContent = bp.format === "full" ? `独立禁选 · 选取 ${bp.team_size || 3} 名武将`
      : `独立禁选 · ${bp.tier_rounds || 3} 轮，每轮选一名`;
    roster.append(note);
  } else {
    const label = classicQuotaLabel(seat);
    if (label) {
      const quota = document.createElement("span");
      quota.className = "seat-roster__note seat-quota";
      quota.classList.toggle("is-over", Boolean(seat.classic_limit && seat.hero_total_count > seat.classic_limit));
      quota.textContent = label;
      roster.append(quota);
    }
    entries.forEach((entry) => roster.append(createSeatHeroTag(seat, entry, {
      showRemove: manageRoster,
      removeDisabled: locked,
    })));
    if (manageRoster) {
      const add = document.createElement("button");
      add.type = "button";
      add.className = "seat-hero-add";
      add.dataset.addHero = String(seat.player_id);
      add.textContent = "+ 添加武将";
      add.disabled = locked;
      add.addEventListener("click", () => {
        if (add.disabled) return;
        openHeroPicker(seat.player_id);
      });
      roster.append(add);
    } else if (!entries.length && !label) {
      const empty = document.createElement("span");
      empty.className = "seat-roster__note";
      empty.textContent = "未选择";
      roster.append(empty);
    }
  }
  if (state.room.mode !== "autochess") card.append(roster);

  const armyKinds = state.room.army_kinds?.length
    ? state.room.army_kinds
    : [
      { kind: "infantry", name: "普通步兵" },
      { kind: "archer", name: "弓兵" },
      { kind: "cavalry", name: "骑兵" },
    ];
  const armyCounts = seat.army_counts || {};
  const armyTotal = Number(seat.army_total_count || 0);
  const manageArmy = canManageSeatArmy(seat) && state.room.army_enabled;
  if (state.room.army_enabled && (manageArmy || armyTotal > 0)) {
    const army = document.createElement("div");
    army.className = "seat-block seat-block--army seat-army";
    const armyTitle = document.createElement("div");
    armyTitle.className = "seat-army__title";
    armyTitle.textContent = armyTotal > 0 ? `士兵 ${armyTotal}` : "士兵";
    army.append(armyTitle);
    armyKinds.forEach((kind) => {
      const row = document.createElement("div");
      row.className = "seat-army__row";
      const name = document.createElement("span");
      name.textContent = kind.name;
      const count = Number(armyCounts[kind.kind] || 0);
      const value = document.createElement("strong");
      value.textContent = String(count);
      row.append(name, value);
      if (manageArmy) {
        const minus = document.createElement("button");
        minus.type = "button";
        minus.className = "seat-army__step";
        minus.textContent = "-";
        minus.disabled = locked || count <= 0;
        minus.addEventListener("click", () => {
          if (minus.disabled) return;
          setSeatArmyComposition(seat.player_id, {
            ...armyCounts,
            [kind.kind]: Math.max(0, count - 1),
          });
        });
        const plus = document.createElement("button");
        plus.type = "button";
        plus.className = "seat-army__step";
        plus.textContent = "+";
        plus.disabled = locked;
        plus.addEventListener("click", () => {
          if (plus.disabled) return;
          setSeatArmyComposition(seat.player_id, {
            ...armyCounts,
            [kind.kind]: count + 1,
          });
        });
        row.append(minus, plus);
      }
      army.append(row);
    });
    card.append(army);
  }

  const lobbyOpen = state.room.status === "lobby";
  const showTeam = Boolean(state.room.viewer_is_host && lobbyOpen);
  const canClaim = Boolean(lobbyOpen && !isViewer && !seat.is_human && state.room.viewer_player_id);
  const showStatus = lobbyOpen && (showTeam || canClaim || seat.is_human || isViewer);
  if (showTeam || showStatus || seat.occupied) {
    const config = document.createElement("div");
    config.className = "seat-block seat-block--config";
    if (showTeam || showStatus) {
      const controls = document.createElement("div");
      controls.className = "seat-controls";
      if (showTeam && state.room.mode !== "autochess") {
        const teamField = createSeatSelect(
          seat,
          "队伍",
          "seatTeam",
          battleTeamOptions,
          String(seat.team_id),
          (value) => setRoomSeatTeam(seat.player_id, value),
        );
        teamField.selectEl.disabled = locked;
        controls.append(teamField);
      }
      if (showStatus) {
        const current = seat.is_human ? "human" : String(seat.controller_type || "open");
        const options = [];
        if (seat.is_human || isViewer) {
          options.push(["human", "真人"]);
        } else if (state.room.viewer_is_host) {
          options.push(["open", "开放"], ["ai", "AI"]);
          if (canClaim) options.push(["claim", "接管"]);
        } else {
          options.push([current, current === "ai" ? "AI" : "开放"], ["claim", "接管"]);
        }
        const statusField = createSeatSelect(
          seat,
          "状态",
          "seatController",
          options,
          seat.is_human || isViewer ? "human" : current,
          (value) => {
            if (value === "claim") claimRoomSeat(seat.player_id);
            else if (state.room.viewer_is_host) setRoomSeatController(seat.player_id, value);
          },
        );
        statusField.selectEl.disabled = Boolean(seat.is_human || isViewer || locked);
        controls.append(statusField);
      }
      if (controls.childElementCount) head.append(controls);
      if (showTeam && isRandomRoomMode()) {
        const quotaRow = document.createElement("div");
        quotaRow.className = "seat-controls";
        const quotaField = document.createElement("label");
        quotaField.className = "seat-control";
        const quotaLabel = document.createElement("span");
        quotaLabel.textContent = "随机配额";
        const quotaInput = document.createElement("input");
        quotaInput.className = "input";
        quotaInput.type = "number";
        quotaInput.min = "0";
        quotaInput.max = String(randomRoomRosterSize());
        quotaInput.step = "1";
        quotaInput.value = String(Number(seat.random_quota || 0));
        quotaInput.dataset.seatQuota = String(seat.player_id);
        quotaInput.disabled = locked;
        const commitQuota = () => setSeatRandomQuota(seat.player_id, quotaInput.value);
        quotaInput.addEventListener("change", commitQuota);
        quotaInput.addEventListener("blur", commitQuota);
        quotaInput.addEventListener("keydown", (event) => {
          if (event.key === "Enter") commitQuota();
        });
        quotaField.append(quotaLabel, quotaInput);
        quotaRow.append(quotaField);
        config.append(quotaRow);
      }
    }
    if (seat.occupied) {
      const ready = Boolean(seat.ready || seat.is_ai);
      const status = document.createElement("div");
      status.className = `seat-status${ready ? " is-ready" : " is-waiting"}`;
      const mark = document.createElement("span");
      mark.className = "seat-status__mark";
      mark.setAttribute("aria-hidden", "true");
      mark.textContent = ready ? "✓" : "×";
      const detail = document.createElement("span");
      detail.textContent = `${readyStateLabel(seat)} · ${connectionStatusLabel(seat.connection_status)}`;
      status.append(mark, detail);
      config.append(status);
    }
    card.append(config);
  }
  const seatActions = document.createElement("div");
  seatActions.className = "seat-actions";
  const minSeats = Number(state.room.seat_count_min || 2);
  if (lobbyOpen && state.room.viewer_is_host && !isViewer && Number(state.room.seat_count) > minSeats && state.room.mode !== "autochess") {
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "ghost";
    remove.textContent = "删除";
    remove.addEventListener("click", () => removeRoomSeat(seat.player_id));
    seatActions.append(remove);
  }
  if (seatActions.childElementCount) card.append(seatActions);
  return card;
}

function returnFromInvite() {
  // 还没有占用席位，返回不需要发离房请求，也不应清掉已存的身份。
  if (state.roomJoinBusy || viewerPlayerId() !== null) return;
  state.homeFlow = "skirmish";
  state.modePickerOpen = false;
  leaveRoomView();
  setScreen("draft");
  void refreshState({preserveScreen: false});
}

function inviteBackButton() {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ghost invite-back";
  button.textContent = "返回大厅";
  button.addEventListener("click", returnFromInvite);
  return button;
}

function renderRoomInvite(roomId, showLobby) {
  const bar = $("lobby-bar");
  if (!bar) return;
  const inviting = Boolean(roomId && !showLobby && state.homeFlow === "skirmish" && viewerPlayerId() === null);
  const code = $("join-room-code");
  const join = $("join-room");
  bar.classList.toggle("is-invite", inviting);
  code.readOnly = inviting || state.roomJoinBusy;
  join.classList.toggle("primary", inviting);
  join.classList.toggle("ghost", !inviting);
  if (!inviting) return;

  // 复用填房间码时的加入按钮和请求，轮询期间只更新文案，保留焦点。
  let details = bar.querySelector(".invite-details");
  if (!details) {
    details = document.createElement("div");
    details.className = "invite-details";
    const nickname = document.createElement("button");
    nickname.type = "button";
    nickname.className = "ghost";
    nickname.addEventListener("click", openProfileModal);
    details.append(document.createElement("strong"), document.createElement("span"), nickname);
    bar.prepend(details);
    bar.append(inviteBackButton());
  }
  const room = state.room;
  const host = room?.seats?.find(seat => seat.is_host);
  const mode = {bp: "BP 禁选", autochess: "自走棋", classic: "战场对战"}[room?.mode];
  bar.dataset.inviteMode = room?.mode || "";
  details.querySelector("strong").textContent = room ? mode || room.mode_name : "正在确认邀请…";
  details.querySelector("span").textContent = room
    ? `房主 ${host?.name || "—"}　·　${room.occupied_seat_count}/${room.seat_count} 席位` : "";
  const nickname = details.querySelector("button");
  nickname.textContent = `昵称　${effectiveProfileName()}　·　修改`;
  nickname.disabled = state.roomJoinBusy;
  bar.querySelector(".invite-back").disabled = state.roomJoinBusy;
  join.textContent = state.roomJoinBusy ? "加入中…" : "加入房间";
  join.disabled = !room || !state.profileReady || state.roomJoinBusy || state.roomCreateBusy || Boolean(state.connectionLostAt);
  $("room-directory")?.classList.add("hidden");
}

export function renderRoomPanels() {
  const showLobby = shouldShowLobbyPanel();
  const roomId = roomQueryId();
  $("room-home").classList.toggle("hidden", showLobby);
  $("room-lobby").classList.toggle("hidden", !showLobby);
  $("join-room-code").value = roomId || state.roomForm.joinRoomCode;
  renderRoomInvite(roomId, showLobby);

  document.body.classList.toggle("in-room-lobby", Boolean(showLobby) && state.screen === "draft");
  // 即使已离房，仍需卸下全屏禁选层，清掉旧的选择。
  renderBpPanel();
  const hostTag = $("room-host-tag");
  if (hostTag) hostTag.classList.toggle("hidden", !(showLobby && state.room?.viewer_is_host));
  const title = $("lobby-title");
  const caption = $("lobby-caption");
  const copyInvite = $("copy-invite");
  const roomBattle = $("room-battle");
  const toggleReady = $("toggle-ready");
  const startRoom = $("start-room");
  const leaveRoomBtn = $("leave-room");
  const deleteRoomBtn = $("delete-room");
  const joinRoomButton = $("join-room");
  const viewerSeat = currentRoomSeat();
  renderRecoveryButton();

  if (!hasRoom()) {
    renderAutoChessPanel();
    // 不在这里写页头。没有房间时玩家可能正在战役、教学或战绩里，页头归
    // renderHomeFlow 按当前流程决定；房间模块只在真的进了房间之后才接管它。
    leaveRoomBtn.classList.add("hidden");
    deleteRoomBtn.classList.add("hidden");
    copyInvite.classList.add("hidden");
    roomBattle.classList.add("hidden");
    if (toggleReady) toggleReady.classList.add("hidden");
    startRoom.classList.add("hidden");
    if (!roomId) joinRoomButton.disabled = state.roomJoinBusy || state.roomCreateBusy || !String($("join-room-code").value || "").trim();
    renderRoomOverflowMenu();
    return;
  }

  if (!showLobby) {
    renderAutoChessPanel();
    title.textContent = "房间邀请";
    if (caption) {
      caption.textContent = state.roomError || "";
      caption.classList.toggle("is-error", Boolean(state.roomError));
    }
    leaveRoomBtn.classList.remove("hidden");
    leaveRoomBtn.disabled = false;
    deleteRoomBtn.classList.toggle("hidden", !state.room.viewer_is_host);
    deleteRoomBtn.disabled = !state.room.viewer_is_host;
    copyInvite.classList.remove("hidden");
    roomBattle.classList.toggle("hidden", !hasBattle() && state.room.mode !== "autochess");
    roomBattle.disabled = !hasBattle() && state.room.mode !== "autochess";
    roomBattle.textContent = state.room.mode === "autochess" ? "进入自走棋战场" : "进入战场";
    roomBattle.classList.add("primary", "room-battle-btn");
    roomBattle.classList.remove("ghost");
    if (toggleReady) toggleReady.classList.add("hidden");
    startRoom.classList.add("hidden");
    renderRoomOverflowMenu();
    return;
  }

  title.textContent = state.room.room_id;
  // 这一行平时空着。建房页此前挂着一整段随状态改写的解说，那些话看一遍就够，
  // 却要一直占着位置；现在只有操作失败时才会有字。
  if (caption) {
    caption.textContent = state.roomError || "";
    caption.classList.toggle("is-error", Boolean(state.roomError));
    if (viewerPlayerId() === null && state.room.is_full && state.room.status === "lobby") {
      caption.textContent = state.roomError || "房间已满，可以在这里等候空位。";
      caption.append(inviteBackButton());
    }
  }

  $("room-code-label").textContent = state.room.room_id;
  $("room-status-label").textContent = state.room.mode === "autochess" && state.room.status !== "lobby"
    ? ({preparation: "备战中", battle: "自动战斗中", finished: "冠军已产生"}[state.room.status] || "自走棋")
    : state.room.status === "lobby"
    ? "等待玩家就绪"
    : (state.room.status === "bp" ? "禁选与分配" : (isGameOver() ? "对局结束" : "对局进行中"));
  $("viewer-seat-label").textContent = state.room.viewer_player_id
    ? `席位 ${state.room.viewer_player_id}`
    : "观战";
  $("viewer-seat-note").textContent = state.room.viewer_name
    ? `${state.room.viewer_name} · ${(viewerSeat?.team_name || "未分队")}${state.room.viewer_is_host ? " · 房主" : ""}`
    : "";
  $("invite-path-label").textContent = state.room.invite_url || state.room.invite_path;

  const modeMeta = roomModeMeta();
  $("room-mode-label").textContent = state.room.mode === "bp"
    ? `BP · ${state.room.bp?.format === "full" ? "沙盒模式（全局选择规则）" : "标准模式（等级随机规则）"}`
    : modeMeta.name;
  const ruleFact = $("room-bp-rule-fact");
  if (ruleFact) {
    const showRule = state.room.mode === "bp";
    ruleFact.classList.toggle("hidden", !showRule);
    if (showRule) {
      const bp = state.room.bp || {};
      const fixed = (bp.rule_catalog || []).find((rule) => rule.code === bp.fixed_rule);
      const rule = bp.individual ? "普通战场" : bp.rule_mode === "fixed" ? (fixed?.name || "无") : "随机";
      $("room-bp-rule-label").textContent = bp.pool_size ? `${rule} · 武将池 ${bp.pool_size} 名` : rule;
    }
  }
  $("room-seat-count-label").textContent = state.room.mode === "autochess"
    ? String(state.room.seat_count)
    : state.room.mode === "bp"
    ? `${state.room.occupied_seat_count} / ${state.room.seat_count}`
    : `${state.room.seat_count} / ${state.room.seat_count_max}`;
  const settings = state.room.room_settings;
  $("room-settings-fact").classList.toggle("hidden", !settings);
  if (settings) {
    const ai = {full: "完整", simple: "简化", tendency: "倾向", model: "模型"}[settings.ai_mode];
    const record = state.room.mode === "autochess" && !settings.autochess_replay
      ? "off" : settings.replay_recording;
    const replay = {off: "不录像", actions: "仅记录动作", full: "本场回看"}[record];
    $("room-settings-label").textContent = `${ai || "默认"} AI · ${replay || "默认录像"}`;
  }
  $("room-random-size-fact").classList.toggle("hidden", !isRandomRoomMode());
  $("room-random-size-label").textContent = String(randomRoomRosterSize());
  const heroLimit = roomHeroLimit();
  const heroLimitFact = $("room-hero-limit-fact");
  const teamSize = state.room.mode === "classic" && state.room.classic_effective_team_size;
  if (heroLimitFact) heroLimitFact.classList.toggle("hidden", ["bp", "autochess"].includes(state.room.mode) || (!heroLimit && !teamSize));
  const quotaCaption = $("room-hero-limit-caption");
  if (quotaCaption) quotaCaption.textContent = teamSize ? (state.room.classic_team_size ? "每队名额" : "每队建议") : "每席上限";
  const heroLimitLabel = $("room-hero-limit-label");
  if (heroLimitLabel) heroLimitLabel.textContent = teamSize ? `${teamSize} 名` : String(heroLimit);
  const timeoutLabel = $("room-turn-timeout-label");
  if (timeoutLabel) {
    const seconds = Number(state.room.turn_timeout_seconds ?? 0);
    timeoutLabel.textContent = state.room.mode === "autochess"
      ? (Number(state.room.chess_prep_seconds ?? 90) > 0 ? `${Number(state.room.chess_prep_seconds ?? 90)} 秒` : "无限")
      : (seconds > 0 ? `${seconds} 秒` : "无限");
  }
  const timeFactLabel = $("room-time-fact-label");
  if (timeFactLabel) timeFactLabel.textContent = state.room.mode === "autochess" ? "备战时间" : "操作时限";
  const roundLimit = Number(state.room.round_limit || 0);
  $("room-round-fact")?.classList.toggle("hidden", !roundLimit || state.room.mode === "autochess");
  const roundLabel = $("room-round-limit");
  if (roundLabel) {
    roundLabel.textContent = roundLimit ? `${roundLimit} 轮` : "";
    if (roundLimit) roundLabel.dataset.roundLimit = String(roundLimit);
    else delete roundLabel.dataset.roundLimit;
  }
  const boardSizeLabel = $("room-board-size-label");
  if (boardSizeLabel) {
    boardSizeLabel.textContent = `${Number(state.room.board_width || 10)}×${Number(state.room.board_height || 10)}`;
  }
  const fillEmpty = $("fill-empty-ai");
  if (fillEmpty) {
    const showFill = Boolean(state.room.viewer_is_host && state.room.mode === "autochess" && state.room.status === "lobby");
    fillEmpty.classList.toggle("hidden", !showFill);
    fillEmpty.disabled = Boolean(state.lobbySubmitting || state.connectionLostAt || state.room.is_full);
  }
  const openSetup = $("open-room-setup");
  if (openSetup) openSetup.classList.toggle("hidden", !canEditRoomSetup());
  const autoConfigure = $("auto-configure-room");
  if (autoConfigure) autoConfigure.classList.toggle("hidden", ["bp", "autochess"].includes(state.room.mode) || !canEditRoomSetup());
  const addSeat = $("add-seat");
  if (addSeat) {
    const maxSeats = Number(state.room.seat_count_max || 4);
    const showAdd = Boolean(
      state.room.viewer_is_host
      && state.room.status === "lobby"
      && state.room.mode !== "autochess" && canEditRoomSetup(),
    );
    addSeat.classList.toggle("hidden", !showAdd);
    addSeat.disabled = Number(state.room.seat_count) >= maxSeats;
  }

  leaveRoomBtn.classList.remove("hidden");
  leaveRoomBtn.disabled = false;
  deleteRoomBtn.classList.toggle("hidden", !state.room.viewer_is_host);
  deleteRoomBtn.disabled = !state.room.viewer_is_host;
  copyInvite.classList.toggle("hidden", !(state.room.invite_url || state.room.invite_path));
  const canEnterChess = state.room.mode === "autochess" && state.room.status !== "lobby";
  roomBattle.classList.toggle("hidden", !hasBattle() && !canEnterChess);
  roomBattle.disabled = !hasBattle() && !canEnterChess;
  roomBattle.textContent = canEnterChess ? "进入自走棋战场" : "进入战场";
  roomBattle.classList.add("primary", "room-battle-btn");
  roomBattle.classList.remove("ghost");
  const waitingForSync = Boolean(state.connectionLostAt || state.reconcilingAction || state.lobbySubmitting);
  if (toggleReady) {
    const canShowReady = Boolean(viewerSeat?.is_human && state.room.status === "lobby");
    toggleReady.textContent = viewerSeat?.ready ? "已准备" : "未准备";
    toggleReady.className = `ready-toggle${viewerSeat?.ready ? " is-ready" : " is-waiting"}`;
    toggleReady.classList.toggle("hidden", !canShowReady);
    toggleReady.disabled = waitingForSync || (!viewerSeat?.ready && !state.room.configuration_ready);
  }
  const canShowStart = state.room.mode === "autochess"
    ? Boolean(state.room.viewer_is_host && state.room.status === "lobby")
    : state.room.status === "finished"
    ? state.room.viewer_player_id !== null
    : Boolean(state.room.viewer_is_host && (state.room.status === "lobby" || state.room.status === "bp" && state.room.bp?.phase === "assign"));
  startRoom.classList.toggle("hidden", !canShowStart);
  startRoom.disabled = waitingForSync || (state.room.status === "finished" ? !state.room.can_rematch : !state.room.can_start);
  startRoom.textContent = state.room.status === "finished"
    ? (state.room.mode === "bp"
      ? (state.room.viewer_is_host ? "进入下一局 BP" : "等待房主开启下一局 BP")
      : (state.room.viewer_is_host ? "同配置再来一局" : "等待房主再开一局"))
    : (state.room.mode === "autochess" ? "开始自走棋" : (state.room.mode === "bp" ? (state.room.status === "lobby" ? "开始禁选" : "完成分配并开战") : (isRandomRoomMode() ? "开始随机对局" : "开始对局")));
  // 开不了局的原因挂在按钮上。它只有在你想开局时才有意义，不值得为它常设一段文字。
  startRoom.title = startRoom.disabled ? String(state.room.start_blocker || "") : "";
  renderRoomOverflowMenu();

  const seatCards = $("seat-cards");
  const inBp = state.room.mode === "bp" && state.room.status === "bp";
  const inChess = state.room.mode === "autochess";
  const teamFormat = $("room-team-format");
  if (teamFormat) teamFormat.textContent = roomLineupFormat(state.room);
  const hint = $("room-team-hint");
  if (hint) {
    hint.classList.toggle("hidden", inChess || state.room.status !== "lobby");
    const setup = isRandomRoomMode()
      ? `每队随机 ${randomRoomRosterSize()} 名，增减席位后自动均分。`
      : state.room.viewer_is_host ? "同队协作，每人一队即可混战。" : "";
    hint.textContent = `${setup}各自首将决定玩家顺序，每人依次行动一名武将。`;
  }
  $("room-setup-section")?.classList.toggle("hidden", inBp || (inChess && state.room.status !== "lobby"));
  seatCards.classList.toggle("hidden", inBp || (inChess && state.room.status !== "lobby"));
  seatCards.replaceChildren();
  (state.room.seats || []).forEach((seat) => seatCards.append(createSeatCard(seat)));
  renderAutoChessPanel();
}

function renderRoomList() {
  const list = $("room-list");
  if (!list) return;
  list.innerHTML = "";
  if (!roomSummaries().length) {
    const empty = document.createElement("div");
    empty.className = "room-list-empty";
    empty.textContent = "当前还没有公开房间。你可以先创建一间，或者稍后等朋友建好房间后直接在这里加入。";
    list.append(empty);
    return;
  }

  roomSummaries().forEach((room) => {
    const remembered = loadStoredIdentity(room.room_id);
    const seatSummary = (room.seats || [])
      .map((seat) => `玩家 ${seat.player_id}：${seat.name || "空位"}${seat.occupied ? ` · ${seatHeroSummary(seat, { randomFallback: room.mode === "random", randomRoom: room })}` : ""}`)
      .join(" / ");

    const card = document.createElement("article");
    card.className = "room-list-card";
    card.innerHTML = `
      <div class="room-list-head">
        <strong>${room.room_id}</strong>
        <span class="room-list-state ${room.status === "battle" ? "is-battle" : ""} ${room.is_full ? "is-full" : ""}">${roomStateLabel(room)}</span>
      </div>
      <div class="room-list-meta">席位 ${room.occupied_seat_count}/${room.seat_count} · ${room.mode_name || roomModeMeta(room.mode).name} · ${room.status === "lobby" ? "等待玩家就绪" : "正在进行或已结束"}</div>
      <div class="room-list-seats">${seatSummary}</div>
      <div class="room-list-note">${remembered.token ? `这个浏览器之前进入过该房间。你可以继续原来的席位，也可以直接用当前昵称“${effectiveProfileName()}”作为新玩家加入。` : `现在可以直接用当前昵称“${effectiveProfileName()}”加入。`}</div>
    `;

    const actions = document.createElement("div");
    actions.className = "room-list-actions";

    const primary = document.createElement("button");
    primary.className = room.can_join ? "primary" : "ghost";
    primary.textContent = room.can_join ? "加入房间" : "查看房间";
    primary.addEventListener("click", () => {
      if (room.can_join) {
        $("join-room-code").value = room.room_id;
        $("lobby-caption").textContent = `已填入房间 ${room.room_id}。点击“加入房间”后，就会以“${effectiveProfileName()}”加入。`;
        renderProfilePanel();
        return;
      }
      syncLocation("draft", room.room_id);
      refreshState({ preserveScreen: false });
    });
    actions.append(primary);

    if (remembered.token || canReclaimSeatByName()) {
      const resume = document.createElement("button");
      resume.className = "ghost";
      resume.textContent = remembered.token ? "继续原席位" : "恢复席位";
      resume.addEventListener("click", () => {
        syncLocation("draft", room.room_id);
        state.roomForm.joinRoomCode = room.room_id;
        resumeStoredSeat(room.room_id);
      });
      actions.append(resume);
    } else if (room.can_join) {
      const fillBtn = document.createElement("button");
      fillBtn.className = "ghost";
      fillBtn.textContent = "填入房间码";
      fillBtn.addEventListener("click", () => {
        $("join-room-code").value = room.room_id;
        $("lobby-caption").textContent = `已填入房间 ${room.room_id}。点击“加入房间”后，就会以“${effectiveProfileName()}”加入。`;
        renderProfilePanel();
      });
      actions.append(fillBtn);
    }

    card.append(actions);
    list.append(card);
  });
}

export function ensureSelectedUnit() {
  const action = selectedAction();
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
  if (isChainMode() && !action) {
    state.selectedUnitId = state.battle.pending_chain?.current_unit_id || "";
    return;
  }
  if (isGameOver()) {
    if (unitById(state.selectedUnitId)) return;
    state.selectedUnitId = allUnits()[0]?.id || "";
    return;
  }
  if (tutorialState()?.step_id === "select_unit") {
    state.selectedUnitId = "";
    return;
  }
  if (!state.selectedUnitId) {
    const controllable = activeBundles().map((entry) => entry.unit_id);
    state.selectedUnitId = controllable[0] || allUnits()[0]?.id || "";
    return;
  }
  const controllable = activeBundles().map((entry) => entry.unit_id);
  if (unitById(state.selectedUnitId) && (!controllable.length || controllable.includes(state.selectedUnitId))) {
    return;
  }
  state.selectedUnitId = controllable[0] || allUnits()[0]?.id || "";
}

export function renderMessage() {
}

// 顶栏只放"你是谁"，不放操作说明——后者归当前屏幕的正文。
function setTopbarContext(text) {
  const node = $("topbar-context");
  if (!node) return;
  node.textContent = text;
  node.classList.toggle("hidden", !text);
}

export function renderHeader() {
  const pill = $("turn-pill");
  delete pill.dataset.roundLimit;
  const caption = $("board-caption");
  // 没有房间时这颗药丸此前恒显示"尚未进入房间"——在主菜单、战役、战绩各屏
  // 都是一句没有信息量的常驻噪声。没内容就不占位。
  if (!hasRoom()) {
    pill.textContent = "";
    pill.classList.add("hidden");
    setTopbarContext("");
    caption.textContent = "\u8bf7\u5148\u521b\u5efa\u623f\u95f4\u6216\u52a0\u5165\u623f\u95f4\u3002";
    return;
  }
  pill.classList.remove("hidden");
  const viewer = currentRoomSeat();
  const viewerLabel = state.room.team_ids?.length && viewer ? `${battleTeamLabel(viewer.team_id)} · 席位 ${viewer.player_id}`
    : `玩家 ${state.room.viewer_player_id}`;
  setTopbarContext(state.room.viewer_player_id ? viewerLabel
    : state.room.status === "lobby" ? "访客" : "观战");
  if (!state.battle) {
    if (state.room.status === "bp") {
      const label = { draft: "禁选中", review: "阵容确认", assign: "控制分配" }[state.room.bp?.phase] || "禁选中";
      pill.textContent = `房间 ${state.room.room_id} · ${label}`;
      caption.textContent = "";
      return;
    }
    if (state.room.mode === "autochess") {
      const phase = state.room.autochess?.phase;
      const label = phase === "preparation" ? "备战中" : phase === "battle" ? "交战中" : phase === "finished" ? "已结束" : "等待开局";
      pill.textContent = `房间 ${state.room.room_id} · ${label}`;
      caption.textContent = "";
      return;
    }
    pill.textContent = `\u623f\u95f4 ${state.room.room_id} \u00b7 ${state.room.status === "lobby" ? "\u5927\u5385\u4e2d" : "\u7b49\u5f85\u5f00\u5c40"}`;
    caption.textContent = isRandomRoomMode()
      ? "\u5bf9\u5c40\u5c1a\u672a\u5f00\u59cb\uff0c\u968f\u673a\u9009\u4eba\u6a21\u5f0f\u4e0b\u65e0\u9700\u624b\u52a8\u9009\u5c06\u3002"
      : "\u5bf9\u5c40\u5c1a\u672a\u5f00\u59cb\uff0c\u8bf7\u5148\u5728\u623f\u95f4\u5927\u5385\u5b8c\u6210\u9009\u5c06\u3002";
    return;
  }
  const lesson = state.room.tutorial;
  if (lesson?.lesson_id && lesson.completed_at && !isReplayMode()) {
    pill.textContent = `教学 · ${lesson.title} · 已完成`;
    caption.textContent = "本关已完成，可以查看武将详情或选择下一步。";
    return;
  }
  const [now, next] = visibleTurns();
  const textOnly = !state.battle.units && !state.battle.turn_preview;
  const nextTurnName = textOnly ? state.battle.next_turn_unit_name : next?.name;
  const nextTurnPlayerId = textOnly ? state.battle.next_turn_player_id : next?.teamId;
  const nextOwner = state.room.team_ids?.length
    ? battleSeatLabel(nextTurnPlayerId, unitById(next?.unitId))
    : `玩家 ${nextTurnPlayerId}`;
  const nextTurnSummary = nextTurnName && nextTurnPlayerId
    ? `下回合：${nextOwner} 的 ${nextTurnName}。`
    : "\u4e0b\u56de\u5408\u5f85\u5b9a\u3002";
  if (isReplayMode()) {
    pill.textContent = `\u623f\u95f4 ${state.room.room_id} \u00b7 \u56de\u653e ${state.replayStepIndex}/${replayMeta().last_step_index}`;
    caption.textContent = state.replayOmniscient
      ? "\u5f53\u524d\u6b63\u5728\u4ee5\u5168\u77e5\u89c6\u89d2\u67e5\u770b\u56de\u653e\u3002"
      : "\u5f53\u524d\u6b63\u5728\u67e5\u770b\u56de\u653e\u3002";
    return;
  }
  if (isGameOver()) {
    const winnerLabel = battleWinnerLabel(state.battle, state.room);
    pill.textContent = `\u623f\u95f4 ${state.room.room_id} \u00b7 ${winnerLabel} \u83b7\u80dc`;
    caption.textContent = `${winnerLabel} \u5df2\u83b7\u80dc\uff0c\u6218\u573a\u5df2\u9501\u5b9a\u3002`;
    return;
  }
  const activeSeat = state.room.seats?.find(seat => seat.player_id === state.room.active_seat_id);
  const acting = activeSeat ? `${battleTeamLabel(activeSeat.team_id)} · 席位 ${activeSeat.player_id}`
    : state.room.team_ids?.length ? battleTeamLabel(state.battle.active_player || inputPlayer()) : `玩家 ${inputPlayer()}`;
  if (isRespawnMode()) {
    const prompt = currentRespawnPrompt();
    const unit = unitById(prompt?.unit_id || "");
    pill.textContent = `房间 ${state.room.room_id} · ${acting} 重新出现中`;
    caption.textContent = prompt?.kind === "hell_rebirth"
      ? `请为 ${unit?.name || "该武将"} 选择返场落点。`
      : `\u8bf7\u4e3a ${unit?.name || "\u6d88\u5931\u5355\u4f4d"} \u9009\u62e9\u91cd\u65b0\u51fa\u73b0\u7684\u4f4d\u7f6e\u3002`;
    return;
  }
  if (isDamageChoiceMode()) {
    const prompt = state.battle.pending_damage_choice;
    pill.textContent = `房间 ${state.room.room_id} · ${acting} 选择效果`;
    caption.textContent = promptAllocation(prompt)
      ? allocationHint(promptAllocation(prompt))
      : isBoardChoice(prompt)
      ? `${prompt.action_name} · ${boardChoiceHint(prompt)}`
      : prompt.kind === "optional_unit_selection"
      ? `${prompt.action_name}：逐名选择合法单位，或点击“完成选择”。`
      : prompt.kind === "required_unit_selection"
      ? `${prompt.action_name}：先选择一名合法单位。`
      : prompt.kind === "required_direction"
      ? `${prompt.action_name}：选择一个方向。`
      : prompt.kind === "required_option_selection"
      ? prompt.action_name
      : prompt.kind === "hell_sacrifice"
      ? "赤候可以技能破坏一名己方地狱单位，或放弃。"
      : prompt.kind === "hell_death_strike"
      ? "刺客临死可选周围一名单位连续反击两次，或放弃。"
      : prompt.kind === "hell_rescue"
      ? "猎人临死可在原格救回一名已破坏的地狱友军，或放弃；猎人仍将延迟回场。"
      : prompt.kind === "rotation"
      ? `安德鲁因【${prompt.action_name}】实际损失 ${prompt.damage} 点生命。请选择队友交换位置，或保持位置。`
      : `拉奥将受到 ${prompt.damage} 点【${prompt.action_name}】伤害。请选择降低一项能力抵消，或承受伤害。`;
    return;
  }
  if (isChainMode()) {
    const current = unitById(state.battle.pending_chain.current_unit_id);
    const sourceSummary = chainQueuedActionPrompt(state.battle.pending_chain);
    pill.textContent = `房间 ${state.room.room_id} · ${current ? acting + " " : ""}连锁中`;
    caption.textContent = `等待 ${current?.name || "响应方"} 响应 ${sourceSummary}`;
    return;
  }
  const activeName = textOnly ? state.battle.active_turn_unit_name : now?.name || "未公开";
  if (state.battle.round_limit > 0) pill.dataset.roundLimit = String(state.battle.round_limit);
  pill.textContent = `\u623f\u95f4 ${state.room.room_id} \u00b7 \u7b2c ${state.battle.round_number} \u8f6e \u00b7 ${activeName}`;
  const owner = now?.teamId ? battleSeatLabel(now.teamId, unitById(now.unitId)) : textOnly ? acting : "";
  caption.textContent = `当前由${owner ? owner + " 的 " : ""}${activeName} 行动。${nextTurnSummary}`;
}

export function renderReplayToolbar() {
  globalThis.WujiangReplayUi?.renderToolbar({
    document,
    state,
    replay: replayMeta(),
    simulation: simulationMeta(),
    replayMode: isReplayMode(),
  });
}

// 房间头部原本并排七个按钮，其中"开始对局"和"离开房间"分量天差地别却长得一样。
// 只留下此刻要推进对局的那几个，其余收进"更多"。这些按钮的 id 和监听都不动，
// 下拉只是换了个容身之处，renderRoomActionButtons 那套 .hidden 开关照旧生效。
const ROOM_OVERFLOW_IDS = ["copy-invite", "recover-room", "leave-room", "delete-room"];

function buildRoomOverflowMenu() {
  const host = document.querySelector(".draft-head-actions");
  if (!host || $("room-overflow")) return;
  const children = ROOM_OVERFLOW_IDS.map((id) => $(id)).filter(Boolean);
  if (!children.length) return;
  const menu = createMenu({ label: "更多", children });
  // 显式赋值而不是走 createMenu 的 id 选项：verify_frontend_dom_ids 认的是
  // `.id = "..."`，让它能把这个运行时建出来的节点算进已知 ID。
  menu.id = "room-overflow";
  host.append(menu);
}

// 收进去的按钮全隐藏时，"更多"就没有内容可展开了。
function renderRoomOverflowMenu() {
  const menu = $("room-overflow");
  if (!menu) return;
  const empty = ROOM_OVERFLOW_IDS.every((id) => $(id)?.classList.contains("hidden") ?? true);
  menu.classList.toggle("is-empty", empty);
  if (empty) menu.closeMenu();
}

export function ensureDynamicUiScaffolding() {
  buildRoomOverflowMenu();
  if (!$("control-tooltip")) {
    const tooltip = document.createElement("div");
    tooltip.id = "control-tooltip";
    tooltip.className = "control-tooltip hidden";
    document.body.append(tooltip);
  }
}
