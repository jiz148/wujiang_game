// Screen routing and modal isolation: UI plumbing both domains need.
import { hasBattle, roomQueryId, syncLocation } from '../core/net.js';
import { render } from '../core/render.js';
import { SCREENS, routeTarget } from '../core/router.js';
import { state } from '../core/state.js';
import { refreshRecentMatches } from '../platform/home.js';
import { clearActionSelection } from '../tactical/session.js';
import { $ } from './dom.js';

export function keyboardHelpIsOpen() {
  return Boolean($("keyboard-help") && !$("keyboard-help").classList.contains("hidden"));
}

export function setModalIsolation(active) {
  document.body.classList.toggle("modal-open", active);
  const shell = document.querySelector(".shell");
  if (!shell) return;
  shell.toggleAttribute("inert", active);
  if (active) shell.setAttribute("aria-hidden", "true");
  else shell.removeAttribute("aria-hidden");
}

// 弹窗不止一个，谁也不该单独决定背景要不要失活：各自渲染完之后统一看一眼当前
// 还有没有开着的层。否则渲染顺序一变，后一个就会把前一个的隔离状态抹掉。
const MODAL_IDS = ["profile-modal", "keyboard-help", "room-setup-dialog", "auto-configure-dialog", "hero-picker", "hero-detail"];

export function anyModalIsOpen() {
  return MODAL_IDS.some((id) => {
    const node = $(id);
    return Boolean(node) && !node.classList.contains("hidden");
  });
}

export function syncModalIsolation() {
  setModalIsolation(anyModalIsOpen());
}

export function setScreen(screen, { renderAfter = true } = {}) {
  if (screen !== "battle" && state.historicalMatchId && screen !== "menu") {
    state.historicalMatchId = "";
    state.room = null;
    state.battle = null;
    state.liveBattle = null;
    state.replayMode = false;
    state.replayStepIndex = 0;
    state.replayOmniscient = false;
    state.playerToken = "";
    state.screen = "draft";
    clearActionSelection();
    syncLocation("draft", "");
    refreshRecentMatches({renderAfter: false}).then(() => render());
    if (renderAfter) render();
    return;
  }
  let next;
  if (screen === "battle") next = hasBattle() ? "battle" : "draft";
  else if (screen === "autochess") next = state.room?.mode === "autochess" ? "autochess" : "draft";
  else if (SCREENS.includes(screen)) next = screen;
  else next = "draft";
  state.screen = next;
  clearActionSelection();
  // 还在核对邀请时也能返回。清掉查询串，迟到的房间快照才不会重新打开它。
  if (next === "menu" && !state.room) syncLocation(next, "");
  else syncLocation(next);
  if (renderAfter) render();
}

export function syncScreen({ preferBattle = false } = {}) {
  const requested = window.location.hash.replace("#", "");
  const roomId = roomQueryId();
  if (requested) {
    const target = routeTarget(requested);
    // 房主已经把这局开进战场。还停在房间大厅的人要跟着进去，
    // 不能因为地址还写着房间大厅就被留在外面。
    if (preferBattle && hasBattle() && !state.holdBattleView && target.screen === "draft" && target.flow === "skirmish") {
      state.screen = "battle";
      state.homeFlow = "skirmish";
      syncLocation("battle");
      return;
    }
    // 地址请求进战斗，但手上没有战斗时不能空落一屏。
    if ((target.screen === "battle" && !hasBattle()) ||
        (target.screen === "autochess" && state.room?.mode !== "autochess")) {
      state.screen = roomId ? "draft" : "menu";
      if (roomId) state.homeFlow = "skirmish";
      return;
    }
    state.screen = target.screen;
    if (target.libraryTab) state.libraryTab = target.libraryTab;
    if (target.flow) state.homeFlow = target.flow;
    return;
  }
  // 好友邀请只有 ?room=，没有 hash。先选中大厅流程，再把页面写入地址栏，
  // 否则空流程会被写成 #menu，下一次轮询便把玩家送回主菜单。
  if (roomId) {
    state.homeFlow = "skirmish";
    state.modePickerOpen = false;
  } else if (state.screen === "menu" || state.screen === "gate") return;
  if (state.room?.mode === "autochess" && state.room?.autochess?.phase !== "lobby") {
    state.screen = "autochess";
  } else if (preferBattle && hasBattle()) {
    state.screen = "battle";
  } else if (roomId) {
    state.screen = "draft";
  } else {
    state.screen = "menu";
  }
  syncLocation(state.screen);
}
