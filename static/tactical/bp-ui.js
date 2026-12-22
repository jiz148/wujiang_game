import { $ } from '../core/dom.js';
import { state } from '../core/state.js';
import { bpChoose, openBpAssign, setBpTeamAi, startRoomBattle } from './room-api.js';
import { hideHeroHover, renderHeroDetails } from './hero-hover.js';
import { traitLines } from './trait-text.js';

function element(tag, text, className = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}

function heroName(code) {
  return heroByCode(code)?.name || code;
}

function teamName(team) {
  return state.room?.seats?.find(seat => Number(seat.team_id) === Number(team))?.team_name || `队伍 ${team}`;
}

let personalRates = false;
let heatVisible = false;

function selectedRates(bp) {
  return (personalRates && bp.rates?.personal ? bp.rates.personal : bp.rates?.overall) || {};
}

function rateText(numerator, denominator) {
  return denominator ? `${(100 * numerator / denominator).toFixed(1)}%` : "—";
}

function winRateLabel(row) {
  return `胜率 ${rateText(row?.wins, row?.picks)}`;
}

const rateScope = {lineup: "各方阵容相同", overall: "全部对局综合"};

function rateControls(bp, draft, matrix) {
  const bar = element("div", "", "bp-rate-controls");
  bar.append(matrix.scope, matrix.search);
  if (bp.phase !== "draft") return bar;
  const options = element("div", "", "bp-rate-options");
  const more = element("button", "统计", "bp-rate-toggle");
  more.type = "button";
  const expand = () => {
    more.setAttribute("aria-expanded", String(Boolean(draft.showOptions)));
    options.classList.toggle("is-open", Boolean(draft.showOptions));
  };
  more.addEventListener("click", () => {
    draft.showOptions = !draft.showOptions;
    expand();
  });
  expand();
  const addSwitch = (text, checked, change, disabled = false) => {
    const label = element("label", "", "switch");
    const input = element("input", "");
    input.type = "checkbox";
    input.setAttribute("role", "switch");
    input.checked = checked;
    input.disabled = disabled;
    input.addEventListener("change", () => {
      change(input.checked);
      renderBpPanel();
      $('bp-panel').querySelector?.(`[aria-label="${text}"]`)?.focus();
    });
    input.setAttribute("aria-label", text);
    if (text === "显示热度") label.title = "蓝色越深，热度越高";
    label.append(input, element("span", "", "switch__track"), element("span", text, "switch__text"));
    options.append(label);
  };
  const personalAvailable = Boolean(bp.rates?.personal);
  addSwitch("仅看我的 BP", personalAvailable && personalRates, value => { personalRates = value; }, !personalAvailable);
  addSwitch("显示热度", heatVisible, value => { heatVisible = value; });
  bar.append(more, options);
  return bar;
}

function baseStats(hero) {
  const strip = element("div", "", "bp-base-stats");
  strip.setAttribute("aria-label", "基础数值");
  for (const [key, label] of [["attack", "攻"], ["defense", "守"], ["speed", "速"], ["attack_range", "范"], ["mana", "魔"]]) {
    const entry = element("span", "");
    entry.append(element("small", label), element("strong", String(hero.stats?.[key] ?? "—")));
    strip.append(entry);
  }
  return strip;
}

function abilityInfo(hero, view) {
  const box = element("div", "", "bp-abilities");
  const expanded = view !== "summary";
  const skills = Object.entries(hero.skill_costs || {});
  const line = element("div", "", "bp-costs");
  if (skills.length) {
    line.append(element("small", "基础消耗"));
    for (const [name, cost] of expanded ? skills : skills.slice(0, 3)) {
      const entry = element("span", name);
      // 保留按目标、按距离、魔力点等原标注。不能用武将的魔力数值推算费用。
      entry.append(element("b", typeof cost === "number" ? `${cost}魔` : cost || "依情况"));
      line.append(entry);
    }
    if (!expanded && skills.length > 3) line.append(element("small", `另 ${skills.length - 3} 项`));
    box.append(line);
  } else if (view !== "full" && hero.raw_trait_text && hero.raw_trait_text !== "无") {
    line.append(element("small", "技能"), element("span", hero.raw_skill_text || "无"));
    box.append(line);
  }
  if (view === "full") {
    const raw = element("div", "", "bp-hero-raw");
    renderHeroDetails(raw, hero);
    box.append(raw);
    return box;
  }
  const traits = traitLines(hero);
  const lines = traits[0][1] === "无" ? [["技能", hero.raw_skill_text || "无"]] : traits;
  for (const [label, text] of lines) {
    const summary = element("p", "", "bp-ability-text");
    summary.append(element("small", label), element("span", text));
    box.append(summary);
  }
  return box;
}

function heroProfile(hero) {
  return [hero.role, hero.attribute, hero.race].filter(Boolean).join(" / ");
}

function createHeroDetails(bp, draft, unavailable) {
  const panel = element("aside", "", "bp-hero-details");
  panel.dataset.bpHeroDetails = "true";
  panel.setAttribute("aria-label", "武将信息");
  const header = element("div", "", "bp-profile-head");
  const body = element("div", "", "bp-hero-details__body");
  // Keep confirmation outside the changing preview. It must not be replaced
  // between pointerdown and click, even when crossing another card.
  const decision = element("div", "", "bp-decision");
  decision.append(header);
  panel.append(decision, body);
  let activeAnchor = null;
  const control = (label, style, run) => {
    const button = element("button", label, style);
    button.type = "button";
    button.addEventListener("click", run);
    return button;
  };
  const removePin = (hero, compact = false) => {
    const button = control("", "bp-unpin", () => {
      draft.pins = draft.pins.filter(code => code !== hero.code);
      draft.view = "full";
      restore();
    });
    if (!compact) button.append(element("span", hero.name));
    button.append(element("span", "×"));
    button.title = `取消固定 ${hero.name}`;
    button.setAttribute("aria-label", `取消固定 ${hero.name}`);
    return button;
  };
  const compare = (pins) => {
    const close = control("返回资料", "bp-compare-close", () => {
      draft.view = "full";
      restore();
    });
    header.append(element("strong", "武将对比", "hero-hover__title"),
      element("small", "基础数值与技能消耗"), close);
    for (const hero of pins) {
      const card = element("section", "", "bp-comparison");
      const title = element("div", "", "bp-comparison__title");
      title.append(element("strong", hero.name), removePin(hero, true));
      const meta = [`${hero.level} 点`, heroProfile(hero), unavailable(hero)].filter(Boolean).join(" · ");
      card.append(title, element("small", meta), baseStats(hero), abilityInfo(hero, "compare"));
      body.append(card);
    }
  };
  const show = (anchor, hero) => {
    if (anchor && draft.view === "compare") return;
    if (anchor && anchor === activeAnchor) return;
    activeAnchor = anchor;
    if (anchor && !draft.previewing) draft.detailsScroll = panel.scrollTop;
    draft.previewing = Boolean(anchor);
    const pins = draft.pins.map(heroByCode).filter(Boolean);
    const comparing = draft.view === "compare" && pins.length === 2;
    const expanded = draft.view === "full" && Boolean(hero);
    panel.classList.toggle("has-hero", Boolean(hero));
    panel.classList.toggle("is-comparing", comparing);
    panel.classList.toggle("is-full", expanded);
    header.replaceChildren();
    body.replaceChildren();
    panel.scrollTop = 0;
    if (comparing) return compare(pins);
    const selected = hero && hero.code === draft.inspectedCode;
    const heading = element("div", "", "bp-profile-name");
    const title = element("strong", "", "hero-hover__title");
    if (hero && bp.phase === "draft") {
      const armed = hero.code === draft.selectedCode;
      title.append(element("span", armed ? "已选中" : "预览", armed ? "bp-view is-chosen" : "bp-view"));
    }
    title.append(element("span", hero?.name || "武将资料"));
    heading.append(title);
    if (hero) {
      const meta = [`${hero.level} 点`, heroProfile(hero), unavailable(hero)].filter(Boolean).join(" · ");
      heading.append(element("small", meta));
    }
    header.append(heading);
    if (pins.length === 2) {
      header.append(control("查看对比", "bp-compare-open", () => {
        draft.view = "compare";
        restore();
      }));
    } else {
      if (pins.length) header.append(removePin(pins[0]));
      if (selected && !draft.pins.includes(hero.code)) {
        header.append(control(pins.length ? "加入对比" : "固定对比", "bp-pin", () => {
          draft.pins.push(hero.code);
          if (draft.pins.length === 2) draft.view = "compare";
          restore();
        }));
      }
    }
    if (!hero) {
      body.append(element("p", pins.length === 1 ? "再点选一名武将，加入对比。" : "点选武将看技能，可固定两名武将对比。"));
      return;
    }
    if (selected) {
      const toggle = control(expanded ? "收起" : "详情", "bp-profile-more", () => {
        draft.view = expanded ? "summary" : "full";
        restore();
      });
      toggle.setAttribute("aria-expanded", String(expanded));
      header.append(toggle);
    }
    const overview = element("div", "", "bp-overview");
    overview.append(baseStats(hero), abilityInfo(hero, draft.view));
    body.append(overview);
    if (bp.phase === "draft") {
      const row = selectedRates(bp)[hero.code] || {};
      const metrics = element("div", "", "bp-hero-rates");
      const side = bp.current_kind === "ban" ? "对手选取" : "当前方选取";
      metrics.append(element("strong", `选取率 ${rateText(row.picks, row.available)}`),
        element("strong", winRateLabel(row)));
      if (row.available) {
        metrics.append(element("small", `${side} · ${rateScope[row.scope] || rateScope.overall}`),
          element("small", `可选 ${row.available} 次 · 选取 ${row.picks} 次 · 获胜 ${row.wins} 次`));
      } else {
        metrics.append(element("small", "当前条件暂无样本"));
      }
      body.append(metrics);
    }
  };
  // 悬停和键盘预览不改动待确认的武将，也不替换已固定的对比。
  const restore = () => {
    show(null, heroByCode(draft.inspectedCode));
    panel.scrollTop = draft.detailsScroll || 0;
  };
  const bind = (anchor, hero) => {
    const reveal = () => show(anchor, hero);
    const leave = () => { if (activeAnchor === anchor) restore(); };
    anchor.addEventListener("mouseenter", reveal);
    anchor.addEventListener("focus", reveal);
    anchor.addEventListener("mouseleave", leave);
    anchor.addEventListener("blur", leave);
  };
  return { panel, decision, bind, restore };
}

function heroByCode(code) {
  return (state.heroes || []).find((hero) => hero.code === code);
}

let activeDraft = null;

function isMyTurn(bp) {
  const captain = bp.captains?.[bp.current_team_id];
  return bp.phase === "draft" && captain != null && Number(captain) === Number(state.room.viewer_player_id);
}

// 多人 BP 的禁选、点数和控制权都以席位为键，只有颜色和胜场按阵营共享。
function draftParticipants(bp, seats) {
  if (bp.individual) return bp.participants;
  return [1, 2].map(team => {
    const people = seats.filter(seat => Number(seat.team_id) === team && (seat.name || seat.occupied));
    return {id: team, team_id: team, name: (people.length === 1 && people[0].name) || teamName(team)};
  });
}

function participantLabel(bp, id) {
  const player = draftParticipants(bp, state.room.seats || []).find(item => Number(item.id) === Number(id));
  return player?.name || `席位 ${id}`;
}

function draftColumns(participants) {
  const teams = new Map();
  for (const player of participants) {
    if (!teams.has(player.team_id)) teams.set(player.team_id, []);
    teams.get(player.team_id).push(player);
  }
  // 同一队的玩家放在同侧。三队或四队时让两侧展示的人数尽量相等。
  const left = [], right = [];
  for (const group of [...teams.values()].sort((a, b) => b.length - a.length)) {
    (left.length <= right.length ? left : right).push(...group);
  }
  return [left, right];
}

function syncBpSelection(room, bp) {
  const identity = JSON.stringify([room.room_id, room.viewer_player_id, bp.draft_id]);
  const step = JSON.stringify([bp.phase, bp.step_index, bp.current_kind, bp.current_team_id]);
  const sameRoom = activeDraft?.identity === identity;
  if (sameRoom && activeDraft.step === step) return activeDraft;
  const index = Number(bp.step_index);
  const previous = sameRoom && bp.phase !== "assign" && index >= activeDraft.index ? activeDraft : null;
  const browse = bp.phase === "draft" ? previous : null;
  const newLevel = browse && bp.format === "tier" && bp.current_level !== browse.level;
  // Browsing belongs to the player. Permission to commit is for one step only.
  activeDraft = {
    identity, step, index, level: bp.current_level, selectedCode: "", pending: false,
    inspectedCode: browse?.inspectedCode || "", query: browse?.query || "",
    scrollTop: newLevel ? 0 : browse?.scrollTop || 0, all: Boolean(browse?.all),
    locateLevel: newLevel && browse.all, collapsedLevels: new Set(browse?.collapsedLevels),
    pins: previous?.pins || [], view: previous?.view === "compare" ? "compare" : browse?.view || "full",
    alert: element("p", "", "bp-error"),
  };
  if (newLevel) activeDraft.collapsedLevels.delete(Number(bp.current_level));
  activeDraft.alert.setAttribute("role", "alert");
  activeDraft.alert.hidden = true;
  return activeDraft;
}

// 服务器拒绝操作时 BP 步数不变，轮询不会重建按钮。原控件必须可以重试。
async function submit(draft, action) {
  if (draft !== activeDraft || draft.pending || state.connectionLostAt) return;
  draft.pending = true;
  draft.alert.hidden = true;
  draft.alert.textContent = "";
  draft.syncControls();
  try {
    await action();
  } finally {
    draft.pending = false;
    if (draft === activeDraft) draft.syncControls();
  }
}

function sideColumn(player, bp, select) {
  const id = Number(player.id);
  const team = Number(player.team_id);
  const kind = bp.current_kind === "ban" ? "ban" : "pick";
  const active = Number(bp.current_team_id) === id && bp.phase === "draft";
  const col = element("section", "", `bp-side is-team-${team}${active ? ` is-active is-${kind}` : ""}`);
  const head = element("div", "", "bp-side__rows");
  const title = element("div", "", "bp-side__row");
  const name = player.name || `席位 ${id}`;
  title.append(element("h4", name));
  if (active) title.append(element("span", kind === "ban" ? "禁用" : "选取", `bp-side__duty is-${kind}`));
  const stats = element("div", "", "bp-side__row");
  if (bp.individual || name !== teamName(team)) {
    const label = bp.individual ? `${teamName(team)} · 席位 ${id}` : teamName(team);
    stats.append(element("span", label, "bp-side__team"));
  }
  if (bp.show_win_count !== false && bp.wins) {
    const winsRow = bp.individual && bp.format !== "tier" ? title : stats;
    winsRow.append(element("span", `胜场 ${bp.wins[team] ?? 0}`, "bp-side__wins"));
  }
  if (bp.format !== "tier") stats.append(element("span", `已用 ${bp.total_levels?.[id] || 0}/${bp.level_cap}`, "bp-side__points"));
  head.append(title, stats);
  col.append(head);
  const tagRow = (kind, label) => {
    const actions = (bp.actions || []).filter((action) => Number(action.team_id) === id && action.kind === kind);
    const row = element("div", "", "bp-tag-row");
    const count = element("span", `${label} ${actions.length}`, "bp-tag-row__title");
    count.dataset.short = `${kind === "ban" ? "禁" : "选"} ${actions.length}`;
    row.append(count);
    for (const action of actions) {
      const tag = element("button", action.hero_name || heroName(action.hero_code), `bp-tag is-${kind}`);
      tag.type = "button";
      tag.dataset.step = String(bp.actions.indexOf(action));
      tag.addEventListener("click", () => select(action.hero_code));
      row.append(tag);
    }
    return row;
  };
  const rule = element("div", "", "rule-divider bp-side__rule");
  const history = element("div", "", "bp-player-history");
  history.append(tagRow("ban", "已禁用"), rule, tagRow("pick", "已选取"));
  col.append(history);
  return col;
}

function searchTerm(value) {
  return String(value || "").normalize("NFKC").toLowerCase().replace(/[。·.\s]/g, "");
}

function heroSearch(bp, draft, board, groups, cells, select) {
  const search = element("input", "", "bp-search");
  search.type = "search";
  search.placeholder = "姓名、定位、技能";
  search.setAttribute("aria-label", "按武将姓名、定位、属性、种族或技能搜索");
  const scope = element("div", "", "bp-pool-scope");
  scope.setAttribute("role", "group");
  scope.setAttribute("aria-label", "武将池范围");
  const reviewing = bp.phase === "review";
  const title = reviewing ? "已选阵容" : bp.current_kind === "ban" ? "本步可禁" : "本步可选";
  const current = element("button", "", "bp-pool-current");
  const all = element("button", "", "bp-pool-all");
  current.type = all.type = "button";
  scope.append(current, all);
  const empty = element("div", "", "bp-search-empty");
  empty.setAttribute("role", "status");
  board.append(empty);
  const resetScroll = () => {
    draft.scrollTop = 0;
    if (board.parentElement) board.parentElement.scrollTop = 0;
  };
  const change = (showAll) => {
    draft.all = showAll;
    filter();
    resetScroll();
  };
  current.addEventListener("click", () => change(false));
  all.addEventListener("click", () => change(true));
  const keywords = (hero) => [hero.name, hero.role, hero.attribute, hero.race,
    ...Object.keys(hero.skill_costs || {})].map(searchTerm);
  const filter = () => {
    const query = draft.query.trim();
    const words = query.split(/\s+/).map(searchTerm).filter(Boolean);
    const matches = (fields) => !query || (words.length && words.every(word => fields.some(field => field.includes(word))));
    let count = 0;
    let inPool = 0;
    cells.forEach((item) => {
      const found = matches(item.keywords ||= keywords(item.hero));
      if (found) {
        inPool++;
        if (item.available) count++;
      }
      item.cell.hidden = !found || (!draft.all && !item.available);
    });
    groups.forEach(({block, heroes, level, collapse}) => {
      block.hidden = !heroes.some(hero => !cells.get(hero.code).cell.hidden);
      collapse(!query && draft.collapsedLevels.has(level));
    });
    current.textContent = `${title} ${count}`;
    all.textContent = `全部 ${inPool}`;
    current.setAttribute("aria-pressed", String(!draft.all));
    all.setAttribute("aria-pressed", String(draft.all));
    board.classList.toggle("is-all", draft.all);
    empty.hidden = Boolean(draft.all ? inPool : count);
    empty.replaceChildren();
    if (!empty.hidden) {
      if (inPool) {
        const reason = reviewing ? "没有匹配的已选武将" : `当前没有${title.slice(2)}的匹配武将`;
        const show = element("button", `查看全部匹配（${inPool}）`, "bp-search-show");
        show.type = "button";
        show.addEventListener("click", () => { change(true); all.focus(); });
        empty.append(element("span", reason), show);
      } else {
        const outside = query && (state.heroes || []).some(hero => !cells.has(hero.code) && matches(keywords(hero)));
        empty.append(element("span", outside ? "匹配的武将不在本局武将池" : "没有匹配的武将"));
      }
      if (query) {
        const clear = element("button", "清除筛选", "bp-search-clear");
        clear.type = "button";
        clear.addEventListener("click", () => {
          search.value = draft.query = "";
          change(false);
        });
        empty.append(clear);
      }
    }
    if (cells.get(draft.selectedCode)?.cell.hidden) select("");
  };
  search.value = draft.query;
  search.addEventListener("input", () => {
    draft.query = search.value;
    filter();
    resetScroll();
  });
  filter();
  return { scope, search };
}

function unavailableReason(bp, hero) {
  const actions = (bp.actions || []).filter(action => action.hero_code === hero.code);
  const ban = actions.find(action => action.kind === "ban");
  if (ban) return `${participantLabel(bp, ban.team_id)}已禁用`;
  const level = Number(hero.level);
  if (bp.auto_banned_levels?.some(value => Number(value) === level)) return "本局已禁用";
  const pick = actions.find(action => action.kind === "pick");
  if (pick) return `${participantLabel(bp, pick.team_id)}已选取`;
  if (bp.phase !== "draft") return "";
  if (bp.format === "tier" && bp.current_level && Number(bp.current_level) !== level) {
    return `本轮限 ${bp.current_level} 点`;
  }
  if (Array.isArray(bp.legal_levels)) {
    return bp.legal_levels.some(value => Number(value) === level) ? "" : "本步不可用";
  }
  const remaining = Number(bp.level_cap || 0) - Number(bp.total_levels?.[bp.current_team_id] || 0);
  return bp.current_kind === "pick" && level > remaining ? "超过剩余点数" : "";
}

function heroBoard(bp, draft, details, commit) {
  const mine = isMyTurn(bp);
  const kind = bp.current_kind === "ban" ? "ban" : "pick";
  const autoBanned = new Set((bp.auto_banned_levels || []).map(Number));
  const actionsFor = (code) => (bp.actions || []).filter((action) => action.hero_code === code);
  const legal = (hero) => !unavailableReason(bp, hero);
  const board = element("div", "", "bp-matrix");
  const pool = bp.hero_pool_codes?.length ? new Set(bp.hero_pool_codes) : null;
  const heroes = (state.heroes || []).filter((hero) => !pool || pool.has(hero.code)).sort((left, right) => (
    Number(left.level) - Number(right.level) || left.name.localeCompare(right.name, "zh")
  ));
  const groups = [];
  heroes.forEach((hero) => {
    const level = Number(hero.level);
    const last = groups[groups.length - 1];
    if (!last || last.level !== level) groups.push({ level, heroes: [hero] });
    else last.heroes.push(hero);
  });
  const cells = new Map();
  if (commit) {
    // 确认按钮与点击提交读取同一个已校验的候选，侧栏查看也走相同的选中流程。
    const candidate = () => {
      const entry = cells.get(draft.selectedCode);
      return mine && entry && !entry.cell.hidden && legal(entry.hero) ? entry.hero : null;
    };
    const verb = kind === "ban" ? "确认禁用" : "确认选取";
    commit.dataset.verb = verb;
    draft.syncControls = () => {
      const hero = candidate();
      commit.hidden = !mine;
      commit.disabled = !hero || draft.pending || Boolean(state.connectionLostAt);
      const label = hero ? `${verb} ${hero.name}` : verb;
      if (commit.textContent !== label) {
        commit.textContent = label;
        commit.setAttribute("aria-label", label);
      }
    };
    commit.addEventListener("click", () => {
      const hero = candidate();
      if (hero && !commit.disabled) void submit(draft, () => bpChoose(hero.code, bp));
    });
  }
  const mark = (code, selected) => {
    const cell = cells.get(code)?.cell;
    if (!cell) return;
    cell.classList.toggle("is-selected", selected);
    cell.setAttribute("aria-pressed", String(selected));
  };
  const select = code => {
    if (draft.pending && code) return;
    draft.view = "full";
    draft.detailsScroll = 0;
    mark(draft.selectedCode, false);
    draft.inspectedCode = code;
    const entry = cells.get(code);
    draft.selectedCode = mine && entry && !entry.cell.hidden && legal(entry.hero) ? code : "";
    mark(draft.selectedCode, true);
    draft.syncControls?.();
    details.restore();
  };
  board.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !draft.selectedCode || draft.pending) return;
    event.preventDefault();
    select("");
  });
  groups.forEach((group) => {
    const current = bp.format === "tier" && Number(bp.current_level) === group.level;
    const block = element("section", "", `bp-level${current ? " is-current" : ""}`);
    if (current) block.setAttribute("aria-current", "step");
    const toggle = element("button", `${group.level} 点`, "bp-level__toggle");
    toggle.type = "button";
    const wrap = element("div", "", "bp-level__heroes");
    group.block = block;
    group.collapse = (closed) => {
      wrap.hidden = closed;
      block.classList.toggle("is-collapsed", closed);
      toggle.classList.toggle("is-collapsed", closed);
      toggle.setAttribute("aria-expanded", String(!closed));
    };
    toggle.addEventListener("click", () => {
      if (wrap.hidden) draft.collapsedLevels.delete(group.level);
      else draft.collapsedLevels.add(group.level);
      group.collapse(!wrap.hidden);
    });
    group.heroes.forEach((hero) => {
      const actions = actionsFor(hero.code);
      const picked = actions.some((action) => action.kind === "pick");
      const tone = (actions.some((action) => action.kind === "ban") || autoBanned.has(group.level)) ? "is-banned"
        : (mine && legal(hero)) ? "is-legal"
        : picked ? "is-picked"
        : "is-dim";
      const cell = element("button", hero.name, `bp-cell ${tone}`);
      cell.type = "button";
      cell.dataset.code = hero.code;
      const reason = unavailableReason(bp, hero);
      const stat = selectedRates(bp)[hero.code];
      const profile = [hero.role, bp.phase === "draft" ? winRateLabel(stat) : ""].filter(Boolean).join(" · ");
      cell.dataset.profile = profile;
      if (bp.phase === "draft" && stat?.picks) cell.dataset.winRate = winRateLabel(stat);
      cell.title = [hero.name, profile, reason].filter(Boolean).join(" · ");
      cell.setAttribute("aria-label", cell.title);
      cell.setAttribute("aria-pressed", "false");
      if (heatVisible && stat?.picks && legal(hero) && tone !== "is-picked") {
        const intensity = (stat.picks / stat.available + stat.wins / stat.picks) / 2;
        cell.classList.add(`bp-heat-${Math.min(3, Math.floor(4 * intensity))}`);
      }
      details.bind(cell, hero);
      cell.addEventListener("click", () => select(draft.selectedCode === hero.code ? "" : hero.code));
      cells.set(hero.code, {cell, hero, available: commit ? !reason : picked});
      wrap.append(cell);
    });
    block.append(toggle, wrap);
    board.append(block);
  });
  const tools = heroSearch(bp, draft, board, groups, cells, select);
  mark(draft.selectedCode, true);
  draft.syncControls?.();
  details.restore();
  return { board, select, ...tools };
}

function ruleNames(modes) {
  const effects = (modes || []).filter((mode) => mode.code !== "double_down");
  const shown = effects.length ? effects : (modes || []);
  return shown.map((mode) => mode.name).filter(Boolean).join("、") || "无";
}

function ruleChip(modes) {
  const wrap = element("div", "", "bp-rule");
  const button = element("button", `规则：${ruleNames(modes)}`, "bp-rule__name");
  button.type = "button";
  const pop = element("div", "", "bp-rule__pop");
  pop.hidden = true;
  button.setAttribute("aria-expanded", "false");
  const listed = (modes || []).filter((mode) => mode.code !== "double_down" || (modes || []).length === 1);
  (listed.length ? listed : modes || []).forEach((mode) => {
    pop.append(element("strong", mode.name || "规则"));
    pop.append(element("p", mode.description || ""));
  });
  const setOpen = (open) => {
    pop.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
  };
  button.addEventListener("click", () => setOpen(pop.hidden));
  wrap.addEventListener("focusout", (event) => {
    if (!wrap.contains(event.relatedTarget)) setOpen(false);
  });
  wrap.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || pop.hidden) return;
    event.stopPropagation();
    setOpen(false);
    button.focus();
  });
  pop.tabIndex = 0;
  wrap.append(button, pop);
  return wrap;
}

function appendDraftHeader(stage, banner, bp, draft) {
  stage.append(banner, draft.alert);
  const skipped = Number(bp.skipped_bans);
  if (bp.format === "full" && skipped > 0) {
    const note = element("p", `因无可禁用武将，本局已自动跳过 ${skipped} 次禁用。`, "bp-skipped-bans");
    note.setAttribute("role", "status");
    stage.append(note);
  }
}

// Use the server's actual order. Individual drafts use seat IDs even when
// several players belong to the same faction. A skipped ban has no slot.
function draftOrder(bp, players, draft, details) {
  const steps = bp.draft_steps;
  if (!steps?.length) return null;
  const reviewing = bp.phase === "review";
  const current = reviewing ? -1 : Number(bp.step_index);
  const strip = element("section", "", "bp-order");
  strip.setAttribute("aria-label", "禁选顺序");
  const track = element("div", "", "bp-order__track");
  track.tabIndex = 0;
  track.setAttribute("role", "list");
  track.setAttribute("aria-label", "禁选步骤，左右滚动查看");
  const rounds = new Map();
  const cells = steps.map((step, index) => {
    const id = Number(step.participant_id);
    const player = players.find(candidate => Number(candidate.id) === id);
    const mine = Number(bp.captains?.[id]) === Number(state.room.viewer_player_id);
    const name = player?.name || `席位 ${id}`;
    const owner = mine ? "我" : name;
    const team = player?.team_id || id;
    const action = bp.actions?.[index];
    const hero = action && heroByCode(action.hero_code);
    const result = action && (action.hero_name || hero?.name || action.hero_code);
    const ban = step.kind === "ban";
    const active = index === current;
    const round = step.round_index;
    const first = round && !rounds.has(round);
    const cell = element("div", "", `bp-order__step is-team-${team} is-${step.kind}`);
    cell.dataset.index = String(index);
    cell.dataset.participant = String(id);
    cell.setAttribute("role", "listitem");
    if (first) {
      rounds.set(round, cell);
      if (index) cell.classList.add("is-round-start");
    }
    if (active) cell.setAttribute("aria-current", "step");
    if (action) cell.classList.add("is-done");
    const level = bp.round_levels?.[round - 1];
    const label = [level && `第${round}轮 · ${level}级`, `第${index + 1}步`, active && "当前",
      bp.individual && `席位 ${id}`, mine ? `${name}（我）` : name, ban ? "禁用" : "选取", result].filter(Boolean).join(" ");
    const body = element(hero ? "button" : "div", "", "bp-order__body");
    body.title = label;
    body.setAttribute("aria-label", label);
    if (hero) {
      body.type = "button";
      details.bind(body, hero);
    }
    const caption = active ? "当前" : result || `第 ${index + 1} 步`;
    body.append(element("b", ban ? "禁" : "选", "bp-order__kind"),
      element("strong", bp.individual ? `${id} ${owner}` : owner),
      element("small", caption));
    cell.append(body);
    track.append(cell);
    return cell;
  });

  // Scroll this strip only. scrollIntoView can move the whole board on phones.
  const anchor = cells[current] || cells[0];
  const scrollTo = left => {
    track.scrollLeft = left;
    updateControls();
  };
  const locate = () => {
    const visible = Math.floor(track.clientWidth / anchor.offsetWidth);
    const context = Math.max(Math.floor(visible / 3), Math.min(draft.recent.length, visible - 1));
    scrollTo(cells[Math.max(0, current - Math.max(1, context))]?.offsetLeft || 0);
  };
  const button = (text, cls, label, click) => {
    const node = element("button", text, `bp-order__${cls}`);
    node.type = "button";
    node.title = label;
    node.setAttribute("aria-label", label);
    node.addEventListener("click", click);
    return node;
  };
  const page = direction => scrollTo(track.scrollLeft + direction * Math.max(1, track.clientWidth - anchor.offsetWidth));
  const prev = button("‹", "prev", "查看前面的禁选步骤", () => page(-1));
  const next = button("›", "next", "查看后面的禁选步骤", () => page(1));
  const home = button(reviewing ? "回到开头" : "回到当前", "home", reviewing ? "回到第一步" : "回到当前步骤", locate);
  function updateControls() {
    const left = track.scrollLeft;
    draft.orderScroll = left;
    prev.disabled = left < 1;
    next.disabled = left + track.clientWidth >= track.scrollWidth - 1;
    home.disabled = anchor.offsetLeft >= left - 1 && anchor.offsetLeft + anchor.offsetWidth <= left + track.clientWidth + 1;
  }
  track.addEventListener("scroll", updateControls, {passive:true});
  track.addEventListener("wheel", event => {
    if (event.deltaX || !event.deltaY || event.ctrlKey || event.shiftKey) return;
    const before = track.scrollLeft;
    track.scrollLeft += event.deltaY * (event.deltaMode ? 32 : 1);
    if (before !== track.scrollLeft) event.preventDefault();
  }, {passive:false});
  strip.append(element("strong", "禁选顺序", "bp-order__title"), prev, track, next, home);
  return {
    strip,
    rounds,
    jump: round => scrollTo(rounds.get(round).offsetLeft),
    mount: () => {
      const resize = () => {
        const left = draft.orderScroll;
        strip.classList.toggle("is-scrollable", false);
        strip.classList.toggle("is-scrollable", track.scrollWidth > track.clientWidth + 1);
        if (left == null && reviewing && draft.recent.length) scrollTo(track.scrollWidth);
        else if (left == null || home.disabled) locate();
        else scrollTo(left);
      };
      resize();
      if (typeof ResizeObserver !== "undefined") {
        const observer = new ResizeObserver(resize);
        observer.observe(strip);
        draft.disconnectOrder = () => observer.disconnect();
      }
    },
  };
}

// Only mark new AI decisions. Never queue a server action or hold up the next turn.
function recentBpAiSteps(bp, seats, previous, draft) {
  if (previous && (draft.identity !== previous.identity || previous === draft)) return [];
  const ai = new Set(seats.filter(seat => seat.is_ai).map(seat => Number(seat.player_id)));
  const steps = [];
  for (let i = previous?.index || 0; i < (bp.actions || []).length; i++) {
    const action = bp.actions[i];
    if (ai.has(Number(bp.captains?.[action.team_id]))) steps.push(i);
    else if (!previous) return []; // Reconnecting mid-draft, not the opening sequence.
  }
  return steps;
}

function highlightBpAiSteps(panel, bp, steps) {
  if (!steps.length || globalThis.WujiangBattleFeedback?.reducedMotion?.()
      || globalThis.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  const interval = Math.min(220, 620 / Math.max(1, steps.length - 1));
  steps.forEach((index, i) => {
    const color = bp.actions[index].kind === "ban" ? "#ff8967" : "#74c5ff";
    const selector = `.bp-tag[data-step="${index}"],.bp-order__step[data-index="${index}"] .bp-order__body`;
    for (const item of panel.querySelectorAll?.(selector) || []) {
      item.animate?.([
        {boxShadow:`inset 0 0 0 2px ${color}, inset 0 0 28px ${color}66`, color:"#fff"},
        {boxShadow:`inset 0 0 0 1px ${color}00, inset 0 0 0 ${color}00`},
      ], {duration:500, delay:i * interval, easing:"ease-out"});
    }
  });
}

function renderDraftStage(panel, bp, seats, draft) {
  const details = createHeroDetails(bp, draft, hero => unavailableReason(bp, hero));
  const reviewing = bp.phase === "review";
  const kind = reviewing ? "pick" : (bp.current_kind === "ban" ? "ban" : "pick");
  const stage = element("div", "", "bp-stage");
  const banner = element("div", "", `bp-phase is-${reviewing ? "assign" : kind}`);
  const mine = isMyTurn(bp);
  if (mine) banner.classList.add("is-mine");
  if (!reviewing && bp.step_count) {
    banner.append(element("span", `第 ${Number(bp.step_index ?? 0) + 1} / ${bp.step_count} 步`, "bp-phase__step"));
  }
  const kindLabel = kind === "ban" ? "禁用" : "选取";
  const who = mine ? "轮到你" : `等待 ${participantLabel(bp, bp.current_team_id)} `;
  const tier = bp.format === "tier" && bp.current_level ? ` · ${bp.current_level}点` : "";
  const reviewLabel = state.room.viewer_is_host ? "禁选结束" : "禁选结束，等待房主进入分配";
  const line = element("p", reviewing ? reviewLabel : `${who}${kindLabel}${tier}`, "bp-phase__line");
  line.setAttribute("role", "status");
  const commit = element("button", reviewing ? "进入分配" : "", reviewing ? "bp-commit" : `bp-commit is-${kind}`);
  commit.type = "button";
  if (reviewing) {
    commit.hidden = !state.room.viewer_is_host;
    draft.syncControls = () => { commit.disabled = commit.hidden || draft.pending || Boolean(state.connectionLostAt); };
    commit.addEventListener("click", () => {
      if (!commit.disabled) void submit(draft, openBpAssign);
    });
  }
  banner.append(line);
  if (bp.pool_size) banner.append(element("span", `武将池 ${bp.pool_size} 名 · 全场不重复`, "bp-phase__pool"));
  if (bp.special_modes?.length) banner.append(ruleChip(bp.special_modes));
  if (!reviewing) {
    const tags = element("div", "", "bp-phase__tags");
    (bp.auto_banned_levels || []).forEach((level) => {
      tags.append(element("span", `Lv ${level} 已禁用`, "bp-phase__ban"));
    });
    if (tags.children.length) banner.append(tags);
  }
  if (reviewing) banner.append(commit);
  else details.decision.append(commit);
  appendDraftHeader(stage, banner, bp, draft);
  const players = draftParticipants(bp, seats);
  const order = draftOrder(bp, players, draft, details);
  if (bp.format === "tier" && Array.isArray(bp.round_levels) && bp.round_levels.length) {
    const schedule = element("section", "", "bp-tier-schedule");
    schedule.setAttribute("aria-label", "本局各轮随机等级");
    schedule.append(element("span", "本局等级", "bp-tier-schedule__title"));
    bp.round_levels.forEach((level, index) => {
      const current = !reviewing && Number(bp.round_index) === index + 1;
      const finished = reviewing || Number(bp.round_index) > index + 1;
      const canJump = order?.rounds.has(index + 1) && bp.round_levels.length > 1;
      const chip = element(canJump ? "button" : "span", `第${index + 1}轮 · ${level}级`,
        `bp-tier-schedule__round${current ? " is-current" : ""}${finished ? " is-finished" : ""}`);
      if (canJump) {
        chip.type = "button";
        chip.title = `查看第${index + 1}轮禁选顺序`;
        chip.addEventListener("click", () => order.jump(index + 1));
      }
      if (current) chip.setAttribute("aria-current", "step");
      schedule.append(chip);
    });
    stage.append(schedule);
  }
  if (order) stage.append(order.strip);
  const layout = element("div", "", `bp-layout${players.length > 2 ? " is-multiplayer" : ""}${players.length === 3 ? " is-three" : ""}`);
  const board = element("div", "", "bp-board");
  const matrix = heroBoard(bp, draft, details, reviewing ? null : commit);
  const toolbar = rateControls(bp, draft, matrix);
  board.append(toolbar);
  board.append(matrix.board);
  const columns = draftColumns(players).map((members, index) => {
    const column = element("div", "", `bp-players ${index === 0 ? "is-left" : "is-right"}`);
    for (const player of members) column.append(sideColumn(player, bp, matrix.select));
    return column;
  });
  layout.append(columns[0], board, columns[1]);
  stage.append(layout, details.panel);
  panel.append(stage);
  order?.mount();
  layout.querySelector?.(".bp-side.is-active")?.scrollIntoView({block:"nearest", inline:"nearest"});
  // 默认只呈现本步候选。用户切换统计或服务器刷新时，保留自己的阅读位置。
  if (!reviewing && bp.format === "tier") {
    stage.querySelector?.(".bp-tier-schedule__round.is-current")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  board.scrollTop = draft.scrollTop ?? 0;
  if (draft.locateLevel) {
    const current = matrix.board.querySelector?.(".bp-level.is-current:not([hidden])");
    if (current) board.scrollTop += current.getBoundingClientRect().top - toolbar.getBoundingClientRect().bottom;
    draft.locateLevel = false;
  }
  board.addEventListener("scroll", () => { draft.scrollTop = board.scrollTop; });
}

function renderAssign(panel, bp, seats, draft) {
  const stage = element("div", "", "bp-stage");
  const banner = element("div", "", "bp-phase is-assign");
  const host = state.room.viewer_is_host;
  banner.append(element("p", host ? "分配控制权" : "等待房主开战", "bp-phase__line"));
  if (bp.special_modes?.length) banner.append(ruleChip(bp.special_modes));
  const start = host ? element("button", "开战", "bp-commit") : null;
  if (start) {
    start.type = "button";
    start.addEventListener("click", () => {
      if (!start.disabled) void submit(draft, startRoomBattle);
    });
    banner.append(start);
  }
  const layout = element("div", "", "bp-assign");
  const switches = [];
  for (const player of draftColumns(draftParticipants(bp, seats)).flat()) {
    const team = Number(player.team_id);
    const id = Number(player.id);
    const card = element("section", "", `bp-side is-team-${team}`);
    const badge = bp.individual ? `${teamName(team)} · 席位 ${id}` : teamName(team);
    card.append(element("span", badge, "bp-side__team"));
    const name = player.name || `席位 ${id}`;
    if (name !== teamName(team)) card.append(element("h4", name));
    const names = (bp.picks?.[id] || []).map((code) => heroName(code));
    card.append(element("p", names.join("、") || "没有选取", "bp-assign__roster"));
    if (bp.show_win_count !== false && bp.wins) {
      card.append(element("div", `胜场 ${bp.wins[team] ?? 0}`, "bp-side__wins"));
    }
    if (bp.format !== "tier") card.append(element("div", `已用 ${bp.total_levels?.[id] || 0}/${bp.level_cap}`, "bp-side__points"));
    const label = element("label", "", "switch");
    const input = document.createElement("input");
    input.type = "checkbox";
    input.checked = bp.team_ai?.[id] !== false;
    const viewer = Number(state.room.viewer_player_id);
    const own = Number(bp.captains?.[id]) === viewer;
    input.setAttribute("aria-label", `${badge}交给 AI`);
    switches.push({input, id, editable: own || (!bp.individual && host)});
    input.addEventListener("change", () => {
      if (!input.disabled) void submit(draft, () => setBpTeamAi(id, input.checked));
    });
    const track = element("span", "", "switch__track");
    track.setAttribute("aria-hidden", "true");
    label.append(input, track, element("span", "交给 AI", "switch__text"));
    card.append(label);
    layout.append(card);
  }
  draft.syncControls = () => {
    if (start) {
      start.disabled = draft.pending || Boolean(state.connectionLostAt) || state.room.can_start === false;
      start.title = state.room.start_blocker || "";
    }
    for (const {input, id, editable} of switches) {
      input.disabled = draft.pending || Boolean(state.connectionLostAt) || !editable;
      if (!draft.pending) input.checked = bp.team_ai?.[id] !== false;
    }
  };
  draft.syncControls();
  appendDraftHeader(stage, banner, bp, draft);
  stage.append(layout);
  panel.append(stage);
}

export function renderBpPanel() {
  const panel = $('bp-panel');
  if (!panel) return;
  const room = state.room;
  const battleBanner = typeof document.getElementById === 'function' ? document.getElementById('bp-battle-mode') : null;
  if (battleBanner) {
    const modes = room?.mode === "bp" && room.status === "battle" ? room.bp?.special_modes || [] : [];
    const ruleKey = modes.map((mode) => `${mode.code || ""}:${mode.name || ""}`).join("|");
    battleBanner.classList.toggle("hidden", !modes.length);
    if (battleBanner.dataset.ruleKey !== ruleKey) {
      battleBanner.dataset.ruleKey = ruleKey;
      battleBanner.replaceChildren();
      if (modes.length) battleBanner.append(ruleChip(modes));
    }
  }
  const inBpFlow = room?.mode === "bp" && room.status === "bp";
  document.body?.classList?.toggle("bp-draft", Boolean(inBpFlow));
  panel.classList.toggle("hidden", !inBpFlow);
  if (!inBpFlow) {
    if (!activeDraft) return;
    activeDraft.disconnectOrder?.();
    activeDraft = null;
    delete panel.dataset.bpPhaseKey;
    panel.replaceChildren();
    hideHeroHover();
    return;
  }
  const bp = room.bp || {};
  const previous = activeDraft;
  if (previous && !previous.previewing) {
    previous.detailsScroll = panel.querySelector?.(".bp-hero-details")?.scrollTop || 0;
  }
  const draft = syncBpSelection(room, bp);
  // 下一次常规轮询会清空 roomError。在玩家重试或步骤改变之前保留失败原因。
  if (state.roomError) {
    draft.alert.textContent = state.roomError;
    draft.alert.hidden = false;
  }
  const phaseKey = JSON.stringify([
    room.room_id,
    room.viewer_player_id,
    room.viewer_is_host,
    room.can_start,
    room.start_blocker,
    bp.draft_id,
    bp.phase,
    bp.step_index,
    bp.step_count,
    bp.draft_steps,
    bp.skipped_bans,
    bp.captains,
    bp.individual,
    bp.participants,
    bp.pool_size,
    bp.level_cap,
    bp.total_levels,
    bp.current_kind,
    bp.current_team_id,
    bp.actions,
    bp.picks,
    bp.team_ai,
    bp.legal_levels,
    bp.auto_banned_levels,
    bp.format,
    bp.current_level,
    bp.round_index,
    bp.round_levels,
    bp.show_win_count,
    bp.wins,
    bp.hero_pool_codes,
    bp.special_modes,
    bp.rates, personalRates, heatVisible,
    (room.seats || []).map((seat) => [seat.player_id, seat.name, seat.team_id]),
  ]);
  if (panel.dataset.bpPhaseKey === phaseKey) {
    draft.syncControls?.();
    return;
  }
  const sameDraft = previous?.identity === draft.identity && bp.phase === "draft";
  const search = sameDraft && panel.querySelector?.(".bp-search");
  const resume = search && document.activeElement === search ? [search.selectionStart, search.selectionEnd] : null;
  if (sameDraft) draft.detailsScroll = previous.detailsScroll;
  previous?.disconnectOrder?.();
  hideHeroHover();
  panel.replaceChildren();
  const seats = room.seats || [];
  if (bp.phase === "assign") {
    renderAssign(panel, bp, seats, draft);
  } else {
    draft.recent = recentBpAiSteps(bp, seats, previous, draft);
    renderDraftStage(panel, bp, seats, draft);
    highlightBpAiSteps(panel, bp, draft.recent);
    if (resume) {
      const field = panel.querySelector(".bp-search");
      field.focus({preventScroll: true});
      field.setSelectionRange(...resume);
    }
    if (draft.detailsScroll) panel.querySelector(".bp-hero-details").scrollTop = draft.detailsScroll;
  }
  panel.dataset.bpPhaseKey = phaseKey;
}
