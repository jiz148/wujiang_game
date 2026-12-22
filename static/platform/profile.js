import { fetchJson, recordProductEvent } from '../core/net.js';
import { state } from '../core/state.js';
import { openProfileModal } from './auth.js';
import { mountProfileFriends } from './profile-friends.js';

let activeProfile = null;

export function closePlayerProfile() {
  activeProfile?.close();
}

export function openPlayerProfile(tab = "overview") {
  const dialog = document.getElementById("player-profile");
  if (!state.authUser || !dialog || dialog.open) return;
  const token = state.authToken;
  const ui = globalThis.WujiangHomeUi;
  const host = dialog.querySelector(".pp-content");
  const filters = dialog.querySelector(".pp-filters");
  const view = {
    tab, mode:"all", days:"0", hero:"", result:"all", page:1, expanded:null,
    search:"", sort:"matches", minimum:false, average:true,
  };
  let version = 0;
  let overview = null;
  let data = null;
  let cleanupFriends = null;
  let rosterScroll = 0;
  let tracked = false;
  const listeners = new AbortController();
  const on = (type, fn) => dialog.addEventListener(type, fn, {signal:listeners.signal});

  function close() {
    version++;
    cleanupFriends?.();
    listeners.abort();
    host.replaceChildren();
    activeProfile = null;
    if (dialog.open) dialog.close();
  }
  activeProfile = {close};

  function showTabs() {
    for (const button of dialog.querySelectorAll("[data-pp-tab]")) {
      button.setAttribute("aria-pressed", String(button.dataset.ppTab === view.tab));
    }
    for (const select of filters.querySelectorAll("select")) select.value = view[select.dataset.ppFilter];
    filters.hidden = dialog.querySelector('[data-pp-action="refresh"]').hidden = view.tab === "friends";
  }

  async function request(hero = "", result = "all", page = 1) {
    const query = new URLSearchParams({mode:view.mode, days:view.days, hero, result, page, page_size:20});
    return fetchJson(`/api/matches/profile?${query}`, {timeoutMs:12000, cache:"no-store"});
  }

  async function renderPage({restoreList = false} = {}) {
    const generation = ++version;
    cleanupFriends?.();
    cleanupFriends = null;
    showTabs();
    host.replaceChildren();
    host.scrollTop = 0;
    if (view.tab === "friends") {
      cleanupFriends = mountProfileFriends(host);
      return;
    }
    const obsolete = () => generation !== version || state.authToken !== token;
    host.innerHTML = '<p class="pp-note" role="status">正在读取战绩…</p>';
    try {
      // Reuse this period's unfiltered summary, including after returning from a hero.
      const needSummary = view.tab !== "matches" || (!view.hero && view.result === "all" && view.page === 1);
      const filtered = view.hero || view.result !== "all" || view.page !== 1;
      const [base, details] = await Promise.all([
        needSummary && !overview ? request() : overview,
        filtered ? request(view.hero, view.result, view.page) : null,
      ]);
      if (obsolete()) return;
      overview = base;
      data = details || base;
      if (view.tab === "matches") host.innerHTML = ui.renderRecentMatches(data, view);
      else if (view.tab === "heroes") {
        host.innerHTML = view.hero ? ui.renderHero(data, view, overview.summary) : ui.renderHeroes(data,view);
        if (restoreList) host.scrollTop = rosterScroll;
      } else host.innerHTML = ui.renderOverview(data, view);
      const opened = host.querySelector(".pp-match[open]");
      if (opened) host.scrollTop = Math.max(0, opened.getBoundingClientRect().top - host.getBoundingClientRect().top - 12);
      if (!tracked) {
        tracked = true;
        void recordProductEvent("progression_view", {source:"profile", empty_state:!data.summary.matches});
      }
    } catch (error) {
      if (obsolete()) return;
      host.innerHTML = `<div class="pp-empty" role="alert"><p>${ui.esc(error.error || "暂时无法读取个人战绩。")}</p>
        <button type="button" data-pp-action="refresh">重试</button></div>`;
    }
  }

  function navigate(tab, hero = "", expanded = null) {
    const restoreList = view.tab === "heroes" && view.hero && tab === "heroes" && !hero;
    if (view.tab === "heroes" && !view.hero) rosterScroll = host.scrollTop;
    Object.assign(view, {tab, hero, expanded, page:1, result:"all"});
    void renderPage({restoreList});
  }
  function updateRoster() {
    const list = host.querySelector(".pp-roster");
    if (list) list.innerHTML = ui.heroRows(data, view);
  }

  on("click", event => {
    if (event.target === dialog) {
      const r = dialog.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) close();
      return;
    }
    const button = event.target.closest("button");
    if (!button) return;
    const d = button.dataset;
    if (d.ppAction === "close") return close();
    if (d.ppAction === "edit") {
      close();
      openProfileModal();
      return;
    }
    if (d.ppTab) return navigate(d.ppTab);
    if (d.ppAction === "heroes") return navigate("heroes");
    if (d.ppAction === "related") return navigate("matches", view.hero);
    if (d.ppHero) return navigate("heroes", d.ppHero);
    if (d.ppMatch != null) return navigate("matches", view.hero, Number(d.ppMatch));
    if (d.ppMode) {
      view.mode = d.ppMode;
      overview = null;
      return navigate("matches");
    }
    if (d.ppAction === "reset") {
      view.mode = "all";
      view.days = "0";
      overview = null;
      return navigate(view.tab);
    }
    if (d.ppAverage) {
      view.average = d.ppAverage === "yes";
      const item = view.hero ? data.heroes.find(h => h.hero_code === view.hero) : data.summary;
      host.querySelector(".pp-combat").outerHTML = ui.combat(item,view.average);
      host.querySelector('[data-pp-average="' + d.ppAverage + '"]').focus({preventScroll:true});
      return;
    }
    if (d.ppPage) {
      view.page += Number(d.ppPage);
      view.expanded = null;
    } else if (d.ppAction === "refresh") overview = null;
    else return;
    void renderPage();
  });
  on("input", event => {
    if (event.target.hasAttribute("data-pp-search")) {
      view.search = event.target.value;
      updateRoster();
    }
  });
  on("change", event => {
    const field = event.target;
    if (field.hasAttribute("data-pp-minimum")) {
      view.minimum = field.checked;
      return updateRoster();
    }
    const key = field.dataset.ppFilter;
    if (!key) return;
    view[key] = field.value;
    if (key === "sort") return updateRoster();
    if (key === "mode" || key === "days") overview = null;
    view.page = 1;
    view.expanded = null;
    void renderPage();
  });
  on("keydown", event => event.stopPropagation());
  on("close", () => { if (!dialog.open) close(); });
  const name = state.authUser.username;
  dialog.querySelector(".pp-username").textContent = name;
  dialog.querySelector(".pp-seal").textContent = Array.from(name)[0]?.toUpperCase() || "";
  dialog.showModal();
  void renderPage();
}
