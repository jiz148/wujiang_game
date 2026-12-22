// 主菜单。
//
// render() 高频重跑，因此结构只建一次，之后只更新会变的文案与可用性。
import { createButton } from '../core/components.js';
import { $ } from '../core/dom.js';
import { state } from '../core/state.js';
import { CAMPAIGN_ENABLED } from '../core/router.js';
import { confirmLogout } from '../core/topbar.js';
import { openPlayerProfile } from './profile.js';
import { setScreen } from '../core/ui.js';
import { leaveRoomView } from '../tactical/session.js';
import { readProgress } from './academy-progress.js';

let root = null;
let accountName = null;

// 从主菜单选一个去处，就意味着离开你正在看的东西。不摘掉房间的话，地址栏上
// 残留的 ?room= 会让房间大厅把目标流程盖掉——点战役却落进遭遇战的房间。
// 房间和席位都还在，可以从遭遇战的房间列表或邀请链接回去。
function leaveSelectedCampaign() {
  // 主菜单的「战役」必须落在大厅/列表，不能带着上一局里选中的存档直接 resume。
  state.strategyCampaign = null;
  state.strategySelectedCityId = "";
  state.strategySelectedCampaignId = 0;
  state.strategyCreateOpen = false;
  state.strategyNoticeKind = "";
}

function goto(flow, chooseMode = false) {
  state.modePickerOpen = chooseMode;
  state.homeFlow = flow;
  leaveRoomView();
  if (flow === "campaign") leaveSelectedCampaign();
  setScreen("draft");
  if (chooseMode) $("mode-classic")?.focus({ preventScroll: true });
  if (flow === "campaign") {
    void import("../strategic/api.js").then(({ refreshStrategyCampaigns }) => refreshStrategyCampaigns());
  }
}

// 战役是大地图。房间大厅是一场一场的对战：模式在创建时选定，而不是进房后再改。
const ENTRY_DEFS = [
  {
    id: "create",
    title: "创建房间",
    desc: "选择模式",
    variant: "primary",
    onClick: () => goto("skirmish", true),
  },
  {
    id: "campaign",
    title: "战役",
    desc: "大地图经营",
    onClick: () => goto("campaign"),
  },
  {
    id: "skirmish",
    title: "房间大厅",
    desc: "加入对局",
    onClick: () => goto("skirmish"),
  },
  {
    id: "tutorial",
    title: "新手教学",
    desc: "入门与自由练习",
    onClick: () => { state.academyPage = "start"; goto("tutorial"); },
  },
  {
    id: "library",
    title: "数据库",
    desc: "武将与技能",
    onClick: () => goto("library"),
  },
  {
    id: "settings",
    title: "设置",
    desc: "声音与偏好",
    onClick: () => goto("settings"),
  },
];

function build(host) {
  host.replaceChildren();

  const layout = document.createElement("div");
  layout.className = "menu-layout";

  const head = document.createElement("div");
  head.className = "menu-head";
  const title = document.createElement("h1");
  title.id = "menu-title";
  title.className = "menu-title";
  title.textContent = "武将";
  head.append(title);

  const list = document.createElement("div");
  list.className = "menu-list";

  for (const def of ENTRY_DEFS) {
    if (def.id === "campaign" && !CAMPAIGN_ENABLED) continue;
    const entry = document.createElement("button");
    entry.type = "button";
    entry.className = "menu-entry";
    entry.dataset.entry = def.id;
    if (def.variant === "primary") entry.classList.add("menu-entry--primary");
    entry.addEventListener("click", def.onClick);

    const caption = document.createElement("span");
    caption.className = "menu-entry__title";
    caption.textContent = def.title;

    entry.append(caption);
    if (def.desc) {
      const desc = document.createElement("span");
      desc.className = "menu-entry__desc";
      desc.textContent = def.desc;
      entry.append(desc);
    }
    list.append(entry);
  }

  const account = document.createElement("div");
  account.className = "menu-account";
  const profile = document.createElement("button");
  profile.type = "button";
  profile.title = "个人主页";
  profile.setAttribute("aria-haspopup", "dialog");
  profile.addEventListener("click", () => openPlayerProfile());
  profile.className = "menu-account__name";
  accountName = document.createElement("span");
  profile.append(accountName);
  account.append(
    profile,
    createButton({ label: "退出登录", variant: "subtle", size: "sm", onClick: confirmLogout }),
  );

  layout.append(head, list, account);
  host.append(layout);
}

export function renderMenu() {
  const host = $("menu-screen");
  if (!host) return;
  if (!root || !host.contains(root)) {
    build(host);
    root = host.firstElementChild;
  }

  if (accountName) accountName.textContent = state.authUser?.username || "";
  const lesson = host.querySelector('[data-entry="tutorial"]');
  if (lesson) {
    const first = !readProgress().done.includes("first_duel");
    lesson.classList.toggle("academy-new", first);
    lesson.querySelector(".menu-entry__desc").textContent = first ? "初次游玩推荐" : "训练与自由练习";
  }
}

export function bindLobbyControls() {
  const feedback = globalThis.WujiangBattleFeedback;
  for (const [control, kind] of [["sound", "sound"], ["motion", "motion"], ["speed", "speed"], ["contrast", "colorblind"]]) {
    $(`settings-${control}`)?.addEventListener("click", () => feedback?.toggle(kind));
  }
  // 捕获阶段读取触发按钮，避免重绘后丢失目标。音效沿用用户已有的声音开关。
  document.addEventListener("click", event => {
    const button = event.target.closest?.("button:enabled");
    if (!button || !button.closest(".menu-layout, .room-home, .room-lobby, .chess-shell, .topbar") ||
        button.id === "settings-sound" || button.closest("#strategy-panel")) return;
    feedback?.tap?.(button.matches(".primary, .menu-entry--primary, .mode-card, .bp-commit, [data-chess-action='place']"));
  }, true);

  document.addEventListener("keydown", event => {
    if (event.isComposing || event.defaultPrevented || event.ctrlKey || event.altKey || event.metaKey ||
        document.querySelector(".modal-open, .dialog-overlay, .menu.is-open")) return;
    if (state.screen === "draft" && !state.room && !state.historicalMatchId &&
        ["skirmish", "settings", "library"].includes(state.homeFlow)) {
      if (event.key === "Enter" && event.target === $("join-room-code")) {
        event.preventDefault();
        $("join-room").click();
        return;
      }
      if (event.key === "Escape" && !event.target.matches("select, input[type=search]")) {
        event.preventDefault();
        if (!event.repeat) $(state.modePickerOpen ? "room-create-back" : "topbar-primary")?.click();
        return;
      }
    }
    const selector = state.screen === "menu" ? ".menu-entry" :
      state.screen === "draft" && state.modePickerOpen && !state.room ? ".mode-card" : null;
    if (!selector || !["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown"].includes(event.key)) return;
    const items = [...document.querySelectorAll(selector + ":enabled")];
    if (!items.length) return;
    event.preventDefault();
    const i = items.indexOf(document.activeElement);
    const delta = ["ArrowLeft", "ArrowUp"].includes(event.key) ? -1 : 1;
    items[i < 0 ? 0 : (i + delta + items.length) % items.length].focus();
  });
}
