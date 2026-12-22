// 顶栏：全站共享的外壳，不属于任何一个游戏域。
//
// 这里原本是六个并排的按钮——主菜单、房间大厅、返回战场、复制邀请链接、昵称、
// 修改昵称——各自靠 .hidden 出没。并排摆开的代价是看不出主次：真正要紧的
// "回到你正在打的那一局"和"退出登录"长得一模一样，而多数时候大半个按钮条
// 都是隐藏的空位。
//
// 现在只留两样：当前上下文里唯一要紧的那个动作，以及一个收着其余操作的账号
// 菜单。次要操作藏进下拉不是为了省地方，而是为了让剩下露在外面的那个有分量。
import { createMenu } from './components.js';
import { confirmDialog } from './dialog.js';
import { $ } from './dom.js';
import { state } from './state.js';
import { setScreen } from './ui.js';
import { effectiveProfileName, openProfileModal } from '../platform/auth.js';
import { openPlayerProfile } from '../platform/profile.js';
import { logoutAuth } from '../platform/home.js';
import { hasRoom } from './net.js';
import { leaveRoom } from '../tactical/room-api.js';

let accountMenu = null;
let profileButton = null;
let primaryButton = null;

export async function confirmLogout() {
  const ok = await confirmDialog({
    title: "退出登录",
    body: "退出后会先离开当前房间，并需要重新登录才能继续。房间还在，其他人可以继续使用。",
    confirmLabel: "退出登录",
    tone: "danger",
  });
  if (ok) logoutAuth();
}

function build(host) {
  host.replaceChildren();

  primaryButton = document.createElement("button");
  primaryButton.type = "button";
  primaryButton.id = "topbar-primary";
  primaryButton.className = "btn btn--sm hidden";

  profileButton = document.createElement("button");
  profileButton.type = "button";
  profileButton.id = "topbar-profile";
  profileButton.title = "个人主页";
  profileButton.setAttribute("aria-haspopup", "dialog");
  profileButton.onclick = () => openPlayerProfile();

  // 此前还有"房间大厅"和"复制邀请链接"两项。前者的显示条件与左边那个上下文
  // 主按钮完全相同（battle 屏且有房间），等于同一件事摆了两遍；后者在房间头部
  // 的"更多"里已经有了。账号菜单收的应该是账号相关的东西。
  accountMenu = createMenu({
    label: "",
    ariaLabel: "账号与导航",
    items: [
      { id: "profile", label: "修改昵称", onClick: () => openProfileModal() },
      { id: "menu", label: "返回主菜单", onClick: () => {
        if (hasRoom()) {
          void leaveRoom();
          return;
        }
        state.strategyCampaign = null;
        state.strategySelectedCityId = "";
        state.strategySelectedCampaignId = 0;
        state.strategyCreateOpen = false;
        state.strategyNoticeKind = "";
        setScreen("menu");
      } },
      { separator: true },
      { id: "logout", label: "退出登录", tone: "danger", onClick: () => confirmLogout() },
    ],
  });
  accountMenu.id = "account-menu";

  host.append(primaryButton, profileButton, accountMenu);
}

function primaryAction() {
  if (state.screen === "draft" && !hasRoom() && !state.historicalMatchId &&
      ["skirmish", "settings", "library"].includes(state.homeFlow)) {
    return { label: "返回主菜单", variant: "subtle", go: () => {
      if (state.roomCreateBusy || state.roomJoinBusy) return;
      state.modePickerOpen = false;
      setScreen("menu");
    } };
  }
  return null;
}

export function renderTopbar() {
  const host = $("topbar-tools");
  if (!host) return;
  if (!accountMenu || !host.contains(accountMenu)) build(host);

  const action = primaryAction();
  primaryButton.classList.toggle("hidden", !action);
  if (action) {
    primaryButton.disabled = Boolean(state.roomCreateBusy || state.roomJoinBusy);
    primaryButton.textContent = action.label;
    primaryButton.classList.toggle("btn--primary", action.variant === "primary");
    primaryButton.classList.toggle("btn--subtle", action.variant !== "primary");
    primaryButton.onclick = action.go;
  }

  profileButton.textContent = effectiveProfileName();
  const inRoom = hasRoom();
  const menuItem = accountMenu.itemEls.get("menu");
  if (menuItem) {
    menuItem.textContent = inRoom ? "退出房间" : "返回主菜单";
    menuItem.classList.toggle("hidden", !inRoom && (state.screen === "menu" || Boolean(action)));
  }
}
