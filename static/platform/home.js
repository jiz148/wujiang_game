// Home screen: entry points and onboarding.
import { $ } from '../core/dom.js';
import { fetchJson, roomNameKey, roomQueryId, roomTokenKey, syncLocation } from '../core/net.js';
import { refreshState, render } from '../core/render.js';
import { syncScreen } from '../core/ui.js';
import { AUTH_TOKEN_KEY, state } from '../core/state.js';
import { saveProfileName, userLoggedIn } from '../platform/auth.js';
import { clearStrategyState } from '../strategic/api.js';
import { closePlayerProfile } from './profile.js';
import { renderLibrary } from './library.js';
import { renderAcademy } from './academy.js';
import { advicePreference, saveAdvicePreference } from '../tactical/advice/preference.js';
import { lessonRoomKey, readProgress, updateProgress } from './academy-progress.js';
import { clearRoomView, loadStoredIdentity } from '../tactical/session.js';
import { showConnectionNotice } from '../core/connection.js';

// 每个流程一屏：面板、页头文案都跟着流程走，而不是把四套内容一起摊在页面上
// 靠 .hidden 互相遮挡。流程名同时就是地址栏的 hash，两边只有一套词汇。
const FLOW_PANELS = {
  campaign: "strategy-panel",
  skirmish: "skirmish-panel",
  tutorial: "quick-start-panel",
  library: "library-panel",
  settings: "settings-panel",
};

// caption 为 null 表示该流程自己写页头说明，或者干脆不需要说明。
// 遭遇战进了房间之后标题是房间码，那比一句玩法介绍有用；没进房间时也只留「遭遇战」。
const FLOW_HEADINGS = {
  campaign: ["战役", null],
  skirmish: ["房间大厅", null],
  settings: ["设置", null],
  tutorial: ["新手教学", null],
  library: ["数据库", null],
};

export function renderHomeFlow() {
  const flow = state.homeFlow;
  for (const [name, id] of Object.entries(FLOW_PANELS)) {
    const panel = $(id);
    const visible = flow === name && (name !== "settings" || (state.screen === "draft" && !state.room));
    if (panel) panel.classList.toggle("hidden", !visible);
  }
  // 房间列表只在房间大厅有意义。正在选模式时这一步只回答「打哪种」，列表先让开。
  const creating = Boolean(state.modePickerOpen) && !state.room && flow === "skirmish";
  const directory = $("room-directory");
  if (directory) directory.classList.toggle("hidden", flow !== "skirmish" || creating);

  if (flow === "settings") {
    const advice = $("settings-advice");
    if (advice) {
      advice.value = advicePreference();
      advice.onchange = () => saveAdvicePreference(advice.value);
    }
    const hints = $("settings-coach");
    if (hints) {
      hints.checked = readProgress().hints;
      hints.onchange = () => updateProgress(data=>{data.hints=hints.checked;});
    }
  }
  renderAcademy();

  // 进了房间之后页头归 renderRoomPanels：标题是房间码，说明只在失败时出现。
  // 操作席位下拉时 renderRoomPanels 会被跳过以免拆掉正在展开的控件；如果这里
  // 仍按流程文案重写，左上角就会在「房间 AB12CD」和「遭遇战」之间来回跳。
  const lobbyTitle = $("lobby-title");
  const lobbyCaption = $("lobby-caption");
  if (!state.room) {
    const [heading, caption] = FLOW_HEADINGS[flow] || ["", ""];
    if (lobbyTitle && heading) lobbyTitle.textContent = creating ? "选择模式" : heading;
    // 加载失败时这里会被写成错误信息，不要用流程文案盖掉它。
    if (lobbyCaption && !state.homeLoadError) {
      lobbyCaption.textContent = state.roomError || caption || "";
      lobbyCaption.classList.toggle("is-error", Boolean(state.roomError));
    }
  }
  $("lobby-bar")?.classList.toggle("hidden", creating);
  renderLibrary();
  $("room-create-step")?.classList.toggle("hidden", !creating);
  const createButton = $("create-room");
  if (createButton) {
    createButton.disabled = Boolean(state.roomCreateBusy || state.roomJoinBusy);
    createButton.classList.toggle("is-busy", Boolean(state.roomCreateBusy));
    createButton.setAttribute("aria-busy", state.roomCreateBusy ? "true" : "false");
    createButton.textContent = state.roomCreateBusy ? "正在创建" : "创建房间";
  }
  const join = $("join-room");
  const code = $("join-room-code");
  if (code) code.readOnly = Boolean(state.roomJoinBusy);
  if (join) {
    join.textContent = state.roomJoinBusy ? "加入中" : "加入";
    join.setAttribute("aria-busy", String(Boolean(state.roomJoinBusy)));
  }
  const back = $("room-create-back");
  if (back) back.disabled = Boolean(state.roomCreateBusy);
  for (const id of ["mode-classic", "mode-bp", "mode-autochess"]) {
    const button = $(id);
    if (button) button.disabled = Boolean(state.roomCreateBusy);
  }
}

export function clearResumableTutorial() {
  state.resumableTutorial = null;
  state.tutorialResumeError = "";
  localStorage.removeItem(lessonRoomKey());
}

export async function refreshResumableTutorial() {
  const roomId = String(localStorage.getItem(lessonRoomKey()) || "").trim();
  if (!roomId) {
    state.resumableTutorial = null;
    state.tutorialResumeError = "";
    return;
  }
  const identity = loadStoredIdentity(roomId);
  if (!identity.token) {
    clearResumableTutorial();
    return;
  }
  try {
    const query = new URLSearchParams({room_id: roomId, player_token: identity.token});
    const payload = await fetchJson(`/api/rooms/state?${query.toString()}`, { timeoutMs: 8000 });
    const room = payload.room || {};
    const tutorial = room.tutorial || null;
    const resumable = room.experience_kind === "tutorial"
      && Boolean(tutorial)
      && !tutorial.completed_at
      && !payload.battle?.winner
      && room.viewer_player_id !== null
      && room.viewer_player_id !== undefined;
    if (!resumable) {
      clearResumableTutorial();
      return;
    }
    state.resumableTutorial = {
      room_id: roomId,
      player_token: identity.token,
      lesson_id: tutorial.lesson_id,
      step_id: tutorial.step_id || "",
      step_title: tutorial.step?.title || tutorial.step_title || "上次步骤",
    };
    state.tutorialResumeError = "";
  } catch (_error) {
    if (_error?.status === 404 || _error?.error?.includes("房间不存在")) clearResumableTutorial();
    state.resumableTutorial = null;
    state.tutorialResumeError = "暂时无法检查上次教学进度；你仍可重新开始，稍后也可以再次检查。";
  }
}

export function normalizeAuthUsername(username) {
  return String(username || "").trim().replace(/\s+/g, " ").slice(0, 32);
}

export function initializeAuthState() {
  state.authToken = localStorage.getItem(AUTH_TOKEN_KEY) || "";
}

export function clearAuthSession(message = "") {
  state.authToken = "";
  state.authUser = null;
  state.authPassword = "";
  state.authMessage = message;
  closePlayerProfile();
  clearStrategyState();
  localStorage.removeItem(AUTH_TOKEN_KEY);
}

function saveAuthSession(sessionToken, user) {
  state.authToken = sessionToken || "";
  state.authUser = user || null;
  state.authPassword = "";
  if (state.authToken) {
    localStorage.setItem(AUTH_TOKEN_KEY, state.authToken);
  }
  if (user?.username) {
    saveProfileName(user.username);
  }
}

export async function refreshAuthSession() {
  if (!state.authToken) return;
  try {
    const payload = await fetchJson("/api/auth/me", {timeoutMs: 8000});
    if (!payload.user) throw {error: "未能确认登录状态，请重试。"};
    saveAuthSession(state.authToken, payload.user);
  } catch (error) {
    // 断网或代理返回异常时，保留令牌交给启动页重试。
    if (error?.status !== 401 || error.transport) throw error;
    clearAuthSession(error.error || "登录状态已失效，请重新登录。");
  }
}

export async function submitAuth(mode) {
  if (state.authBusy) return;
  const username = normalizeAuthUsername(state.authUsername);
  const password = state.authPassword;
  if (!username || !password) {
    state.authMessage = "请输入用户名和密码。";
    render();
    return;
  }
  state.authBusy = true;
  state.authMessage = mode === "register" ? "正在注册..." : "正在登录...";
  render();
  try {
    const payload = await fetchJson(`/api/auth/${mode}`, {
      method: "POST",
      body: JSON.stringify({ username, password }),
      timeoutMs: 12000,
    });
    saveAuthSession(payload.session_token, payload.user);
    state.authUsername = "";
    state.authMessage = mode === "register" ? "注册成功，已登录。" : "登录成功。";
    if (roomQueryId()) {
      // 登录和注册都回到邀请页。只读房间，玩家确认昵称后才提交加入。
      syncScreen();
    }
    void refreshState({preserveScreen: false});
  } catch (error) {
    state.authMessage = error.error || "账号操作失败。";
  } finally {
    state.authBusy = false;
    render();
  }
}

export async function logoutAuth() {
  if (state.authBusy) return;
  state.authBusy = true;
  render();
  const roomId = state.room?.room_id;
  const token = state.playerToken;
  if (roomId && token && state.room?.viewer_player_id != null) {
    try {
      await fetchJson("/api/rooms/leave", {
        method: "POST",
        body: JSON.stringify({ room_id: roomId, player_token: token }),
      });
    } catch (_error) {
      // 登录会话仍然要结束。席位释放失败时，本地也不再占着这个房间。
    }
  }
  if (roomId) {
    const tokenKey = roomTokenKey(roomId);
    const nameKey = roomNameKey(roomId);
    sessionStorage.removeItem(tokenKey);
    sessionStorage.removeItem(nameKey);
    localStorage.removeItem(tokenKey);
    localStorage.removeItem(nameKey);
  }
  clearRoomView();
  showConnectionNotice();
  if (roomId) syncLocation("menu", "");
  try {
    await fetchJson("/api/auth/logout", {
      method: "POST",
      body: JSON.stringify({ session_token: state.authToken }),
    });
  } catch (error) {
    state.authMessage = error.error || "退出登录时出现问题。";
  } finally {
    clearAuthSession("已退出登录。");
    state.authBusy = false;
    if (roomId) state.screen = "menu";
    render();
  }
}
