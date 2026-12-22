// Application entry point: wires the modules together and boots the UI.
import { bindEvents, ensureDynamicUiScaffolding } from './core/events.js';
import { recordProductEvent, roomQueryId } from './core/net.js';
import { refreshState, render } from './core/render.js';
import { retryBattleSubmission } from './tactical/room-api.js';
import { markConnectionLost, showConnectionNotice } from './core/connection.js';
import { state, ui } from './core/state.js';
import { initializeProfileState } from './platform/auth.js';
import { initializeAuthState, refreshAuthSession } from './platform/home.js';
import { hydrateStaticLabels, syncIdentityFromUrl } from './tactical/session.js';
import { roomPollDelay } from './tactical/spectator-timing.js';
import { bindSelectionTools } from './tactical/selection-tools.js';
import { bindBattleControls } from './tactical/battle-controls.js';
import { bindActionRecap } from './tactical/action-recap.js';

// 界面整个由 JS 渲染，因此一次未捕获的异常就等于一块空白或一个卡住不动的按钮，
// 玩家无从判断是网络问题还是程序缺陷。render() 又几乎被所有交互调用，它抛出的
// 错误往往在某个 async 回调里变成静默的 promise rejection——控制台干净，界面已死。
// 所以这里把三条路径（启动、同步异常、未处理的 rejection）都收进同一个横幅。
let failureReported = false;

function reportFailure(error) {
  if (failureReported) return;
  failureReported = true;
  // 启动阶段出错时外壳还是隐藏的，不揭开就只剩一片空白。
  document.body.classList.remove("is-booting");
  showConnectionNotice();
  const detail = error?.stack || error?.message || String(error);
  const host = document.getElementById("main-content") || document.body;
  const banner = document.createElement("div");
  banner.className = "boot-error";
  banner.setAttribute("role", "alert");

  const title = document.createElement("strong");
  title.textContent = "界面出错";
  const note = document.createElement("p");
  note.textContent = "这是程序缺陷，不是网络问题。请把下面的信息反馈给我们。";
  const trace = document.createElement("pre");
  trace.className = "boot-error__trace";
  trace.textContent = detail;

  banner.append(title, note, trace);
  host.prepend(banner);
}

window.addEventListener("error", (event) => reportFailure(event.error || event.message));
window.addEventListener("unhandledrejection", (event) => reportFailure(event.reason));

let checkingSession = false;
let sessionReady = false;

async function connectSession() {
  if (checkingSession) return;
  checkingSession = true;
  try {
    await refreshAuthSession();
    sessionReady = true;
    recordProductEvent("home_view", {
      entry_state: state.authUser ? "logged_in" : "anonymous",
    });
    if (!state.authUser) {
      state.connectionLostAt = ui.pollBackoffMs = 0;
      showConnectionNotice();
      render();
      return;
    }
    syncIdentityFromUrl();
    await refreshState({ preserveScreen: false });
  } catch (error) {
    if (error instanceof Error || sessionReady) throw error;
    markConnectionLost();
  } finally {
    checkingSession = false;
  }
}

function reconnect() {
  if (document.hidden || checkingSession || ui.refreshInFlight) return;
  ui.nextHomePollAt = ui.nextRoomPollAt = Date.now() + 4000;
  if (!sessionReady) void connectSession().catch(reportFailure);
  else if (state.authUser) void refreshState();
}

// A failed stylesheet does not stop DOMContentLoaded. Retry only those requests,
// preserving link order. Never wait indefinitely or reload a running match.
function retryMissingStyles() {
  const root = getComputedStyle(document.documentElement);
  const missing = Array.from(document.querySelectorAll('link[rel="stylesheet"]')).filter(link => {
    if (link.disabled || new URL(link.href).origin !== location.origin) return false;
    // The last rule in each critical sheet also detects a stale or partial response.
    if (link.dataset.layout && !root.getPropertyValue(link.dataset.layout)) return true;
    // A failed same-origin request may still have an empty or unreadable sheet.
    try { return !link.sheet?.cssRules.length; } catch { return true; }
  });
  if (!missing.length) return;
  const requests = missing.map(link => new Promise(resolve => {
    const url = new URL(link.href);
    url.searchParams.set("retry", "1");
    link.addEventListener("load", resolve, {once:true});
    link.addEventListener("error", resolve, {once:true});
    link.href = url.href;
  }));
  return Promise.race([Promise.all(requests), new Promise(resolve => setTimeout(resolve, 1200))]);
}

window.addEventListener("DOMContentLoaded", async () => {
  try {
    const retry = retryMissingStyles();
    if (retry) await retry;
    hydrateStaticLabels();
    initializeAuthState();
    initializeProfileState();
    ensureDynamicUiScaffolding();
    globalThis.WujiangBattleFeedback?.initialize();
    bindEvents();
    bindSelectionTools(render);
    bindBattleControls(render);
    bindActionRecap();
    document.getElementById("connection-retry").addEventListener("click", () => {
      if (document.getElementById("connection-notice").dataset.tone === "resubmit") retryBattleSubmission();
      else reconnect();
    });
    void connectSession().catch(reportFailure);
  } catch (error) {
    reportFailure(error);
    return;
  }

  // 这不是 WebSocket。大厅和对局里别人的变化靠短轮询拉 /api/rooms/state。
  // 自走棋观战与 AI 移动预览最多每秒取五帧，玩家选招时保持原周期。
  // 上一次还没回来就不发下一次，断线会逐步退避，避免把页面堵死。
  ui.pollHandle = window.setInterval(() => {
    if (checkingSession || ui.refreshInFlight) return;
    const now = Date.now();
    if (!sessionReady) {
      if (now >= ui.nextHomePollAt && !document.hidden) void connectSession().catch(reportFailure);
      return;
    }
    if (!state.authUser) return;
    if (!roomQueryId()) {
      if (now < ui.nextHomePollAt) return;
      ui.nextHomePollAt = now + 4000;
      refreshState({ preserveScreen: false });
      return;
    }
    const delay = roomPollDelay(state.room, document.hidden, ui.pollBackoffMs);
    if (now < ui.nextRoomPollAt) return;
    ui.nextRoomPollAt = now + delay;
    refreshState();
  }, 100);

  document.addEventListener("visibilitychange", () => {
    ui.nextRoomPollAt = document.hidden ? Date.now() + 5000 : 0;
    if (!document.hidden && state.connectionLostAt) reconnect();
  });
  window.addEventListener("online", reconnect);
  window.addEventListener("offline", () => {
    if (!sessionReady || (state.authUser && !state.historicalMatchId)) {
      markConnectionLost();
      if (state.room) render();
    }
  });
});
