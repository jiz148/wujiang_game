// 遭遇战大厅的弹窗：房间设置、自动配置、选将、武将详情。
//
// 建房页此前把模式、席位数、席位卡和一整座武将库摊在同一屏上。每样东西都只分到
// 一点地方，谁也看不清；而武将库那几十张卡片会把席位挤到屏幕之外，偏偏"谁坐在
// 哪、带了谁"才是这一页真正要回答的问题。
//
// 现在页面上只留席位。设置是开局前调一次的东西，选将是一次挑完就走的动作，
// 两者都点开才出现。武将名单保留紧凑行，悬停可快速看完整资料，点击可固定打开详情。
import { $ } from '../core/dom.js';
import { traitLines } from './trait-text.js';
import { fetchJson, hasRoom, viewerPlayerId } from '../core/net.js';
import { render } from '../core/render.js';
import { state } from '../core/state.js';
import { applyRoomPayload, autoConfigureRoom, availableRoomModes, isRandomRoomMode, reportRoomError, selectRoomHero, setBpSettings, setRandomRosterSize, setRoomArmyEnabled, setRoomBoardSize, setRoomChessPrep, setRoomHeroLimit, setRoomMode, setRoomSeatCount, setRoomTurnTimeout } from '../tactical/room-api.js';
import { randomRoomRosterSize, seatHeroCount, seatIdentityLabel, setRoomEditSeat } from '../tactical/targeting.js';
import { bindHeroHover, hideHeroHover } from './hero-hover.js';
import { battleTeamLabel } from './teams.js';

function heroByCode(code) {
  return (state.heroes || []).find((hero) => hero.code === code) || null;
}

function heroName(code) {
  return heroByCode(code)?.name || code;
}

function seatById(seatId) {
  const id = Number(seatId || 0);
  if (!id) return null;
  return (state.room?.seats || []).find((seat) => seat.player_id === id) || null;
}

/** 真人点了准备之后，这张卡就锁住：改阵容得先取消准备。AI 是自动准备，房主仍要能配。 */
export function isSeatLocked(seat) {
  return Boolean(seat?.ready && seat.is_human);
}

/** 这个席位的阵容归谁管：自己的席位，或房主手上的 AI 席位。准备锁定另算。 */
export function canManageSeatRoster(seat) {
  if (!seat || !hasRoom() || state.room?.status !== "lobby") return false;
  if (state.room?.launch_context && state.room.launch_context.allow_roster_edit === false) return false;
  if (isRandomRoomMode() || state.room?.mode === "bp" || state.room?.mode === "autochess") return false;
  if (seat.player_id === viewerPlayerId()) return true;
  return Boolean(state.room?.viewer_is_host && seat.is_ai);
}

/** 遭遇战配兵：随机模式下也可以加士兵，战役房间则跟阵容一样锁住。 */
export function canManageSeatArmy(seat) {
  if (!seat || !hasRoom() || state.room?.status !== "lobby") return false;
  // BP 和自走棋的阵容不走士兵配置。BP 在禁选里决定武将，自走棋在备战里买棋子。
  if (state.room?.mode === "bp" || state.room?.mode === "autochess") return false;
  if (state.room?.launch_context && state.room.launch_context.allow_roster_edit === false) return false;
  if (seat.player_id === viewerPlayerId()) return true;
  return Boolean(state.room?.viewer_is_host && seat.is_ai);
}

/** 能不能给这个席位改阵容。准备之后只是锁住，叉号还在，只是点不了。 */
export function canConfigureSeat(seat) {
  return canManageSeatRoster(seat) && !isSeatLocked(seat);
}

export function roomHeroLimit(seat = null) {
  const limit = Number(seat?.classic_limit ?? state.room?.hero_limit ?? 0);
  return limit > 0 ? limit : 0;
}

export function classicQuotaLabel(seat) {
  if (state.room?.mode !== "classic" || !seat?.classic_quota) return "";
  const count = Number(seat.hero_total_count || 0);
  return seat.classic_limit
    ? `已选 ${count} / ${seat.classic_quota} 名${count > seat.classic_limit ? " · 请减员" : ""}`
    : `已选 ${count} 名 · 建议 ${seat.classic_quota} 名`;
}

export function seatAtHeroLimit(seat) {
  const limit = roomHeroLimit(seat);
  if (!limit) return false;
  return Number(seat?.hero_total_count || 0) >= limit;
}

export function canEditRoomSetup() {
  if (state.room?.launch_context && state.room.launch_context.allow_roster_edit === false) return false;
  return Boolean(hasRoom() && state.room?.viewer_is_host && state.room?.status === "lobby");
}

export function seatHeroEntries(seat) {
  return Object.entries(seat?.hero_counts || {})
    .filter(([, count]) => Number(count) > 0)
    .map(([code, count]) => ({ code, name: heroName(code), count: Number(count) }));
}

function rosterExactlyMatches(seat, heroCodes) {
  if (!seat || !Array.isArray(heroCodes)) return false;
  const expected = new Map();
  heroCodes.forEach((code) => expected.set(code, (expected.get(code) || 0) + 1));
  const selected = seatHeroEntries(seat);
  if (selected.length !== expected.size) return false;
  return selected.every((entry) => entry.count === Number(expected.get(entry.code) || 0));
}

export function openRoomSetup() {
  if (!canEditRoomSetup()) return;
  const currentLimit = Number(state.room.hero_limit || 0);
  state.roomSetupDraft = {
    mode: String(state.room.mode || ""),
    seatCount: String(state.room.seat_count || 2),
    randomRosterSize: String(randomRoomRosterSize()),
    randomRosterEdited: false,
    bpTeamSize: String(state.room.bp?.team_size || 3),
    bpLevelCap: String(state.room.bp?.level_cap || 15),
    bpLevelCaps: {...(state.room.bp?.level_caps || {3: 15, 5: 25})},
    bpShowWinCount: state.room.bp?.show_win_count !== false,
    bpFormat: state.room.bp?.format === "full" ? "full" : "tier",
    bpTierPool: Array.isArray(state.room.bp?.tier_pool) && state.room.bp.tier_pool.length
      ? state.room.bp.tier_pool.map(Number)
      : [1, 2, 3, 4, 5, 6, 7, 8, 9, 10],
    bpTierRounds: String(Math.max(1, Math.min(12, Number(state.room.bp?.tier_rounds) || 3))),
    bpRuleMode: state.room.bp?.rule_mode === "fixed" ? "fixed" : "random",
    bpFixedRule: state.room.bp?.fixed_rule || "none",
    bpRulePool: Array.isArray(state.room.bp?.rule_pool) ? state.room.bp.rule_pool.map(String) : [],
    heroLimitEnabled: currentLimit > 0,
    classicTeamSize: currentLimit > 0 ? "seat" : String(state.room.classic_team_size || 0),
    heroLimit: String(currentLimit > 0 ? currentLimit : 5),
    armyEnabled: Boolean(state.room.army_enabled),
    turnTimeout: String(Number(state.room.turn_timeout_seconds ?? 0)),
    chessPrep: String(Number(state.room.chess_prep_seconds ?? 90)),
    boardWidth: String(Number(state.room.board_width || 10)),
    boardHeight: String(Number(state.room.board_height || 10)),
  };
  state.roomSetupOpen = true;
  render();
}

export function closeRoomSetup() {
  state.roomSetupOpen = false;
  state.roomSetupDraft = null;
  render();
}

function autoConfigureCountLimit() {
  const limits = (state.room?.seats || []).map(seat => seat.classic_limit).filter(value => value > 0);
  return Math.min(12, ...limits);
}

function clampAutoConfigureCount(value) {
  const raw = Number.parseInt(value, 10);
  return Math.max(1, Math.min(autoConfigureCountLimit(), Number.isFinite(raw) ? raw : 3));
}

function clampAutoConfigurePoints(value) {
  const raw = Number.parseInt(value, 10);
  if (!Number.isFinite(raw)) return 15;
  return Math.max(10, Math.min(50, raw));
}

export function openAutoConfigure() {
  if (!canEditRoomSetup()) return;
  state.autoConfigureDraft = {
    method: state.room.mode === "classic" ? "team" : "count",
    count: String(clampAutoConfigureCount(3)),
    points: "15",
    allowDuplicates: false,
  };
  state.autoConfigureOpen = true;
  render();
}

export function closeAutoConfigure() {
  state.autoConfigureOpen = false;
  state.autoConfigureDraft = null;
  render();
}

export function updateAutoConfigureDraft(field, value) {
  if (!state.autoConfigureDraft) return;
  if (field === "allowDuplicates") {
    state.autoConfigureDraft.allowDuplicates = Boolean(value);
    return;
  }
  if (field === "method") {
    state.autoConfigureDraft.method = ["team", "points"].includes(value) ? value : "count";
    return;
  }
  state.autoConfigureDraft[field] = String(value);
}

export async function confirmAutoConfigure() {
  const draft = state.autoConfigureDraft;
  if (!draft || !canEditRoomSetup()) {
    closeAutoConfigure();
    return;
  }
  const method = draft.method;
  const count = clampAutoConfigureCount(draft.count);
  const points = clampAutoConfigurePoints(draft.points);
  const allowDuplicates = Boolean(draft.allowDuplicates);
  state.autoConfigureOpen = false;
  state.autoConfigureDraft = null;
  await autoConfigureRoom({ method, count, points, allowDuplicates });
  render();
}

export function renderAutoConfigureDialog() {
  const modal = $("auto-configure-dialog");
  if (!modal) return;
  const open = Boolean(state.autoConfigureOpen && state.autoConfigureDraft && canEditRoomSetup());
  modal.classList.toggle("hidden", !open);
  modal.setAttribute("aria-hidden", open ? "false" : "true");
  if (!open) {
    state.autoConfigureOpen = false;
    state.autoConfigureDraft = null;
    return;
  }
  const draft = state.autoConfigureDraft;
  const isClassic = state.room.mode === "classic";
  if (!isClassic && draft.method === "team") draft.method = "count";
  $("auto-configure-team-option")?.classList.toggle("hidden", !isClassic);
  const methodTeam = $("auto-configure-method-team");
  if (methodTeam) methodTeam.checked = draft.method === "team";
  const hint = $("auto-configure-team-hint");
  if (hint) {
    hint.classList.toggle("hidden", draft.method !== "team");
    if (draft.method === "team") {
      const needs = (state.room.seats || []).flatMap(seat => {
        const missing = seat.classic_quota - (seat.hero_total_count || 0);
        return missing > 0 ? [`席位 ${seat.player_id} 补 ${missing} 名`] : [];
      });
      hint.textContent = needs.length ? `保留已选武将。${needs.join("，")}。` : "各席名额已满，保留当前阵容。";
    }
  }
  const confirm = $("auto-configure-confirm");
  if (confirm) confirm.textContent = draft.method === "team" ? "补齐阵容" : "自动分配";
  const methodCount = $("auto-configure-method-count");
  const methodPoints = $("auto-configure-method-points");
  if (methodCount) methodCount.checked = draft.method === "count";
  if (methodPoints) methodPoints.checked = draft.method === "points";
  const countControl = $("auto-configure-count-control");
  const pointsControl = $("auto-configure-points-control");
  countControl?.classList.toggle("hidden", draft.method !== "count");
  pointsControl?.classList.toggle("hidden", draft.method !== "points");
  const countInput = $("auto-configure-count-input");
  if (countInput) {
    countInput.max = String(autoConfigureCountLimit());
    if (document.activeElement !== countInput) countInput.value = draft.count;
  }
  const countHint = $("auto-configure-count-hint");
  if (countHint) countHint.textContent = `每席最多 ${autoConfigureCountLimit()} 名，重新随机分配会替换已选武将。`;
  const seatHint = $("auto-configure-seat-hint");
  if (seatHint) seatHint.textContent = isRandomRoomMode() ? "随机选人只将空席改为 AI，不改阵容。" : "空席位会改成 AI。";
  const pointsInput = $("auto-configure-points-input");
  if (pointsInput && document.activeElement !== pointsInput) pointsInput.value = draft.points;
  const duplicates = $("auto-configure-allow-duplicates");
  if (duplicates) duplicates.checked = Boolean(draft.allowDuplicates);
}

/**
 * 逐项提交改动。
 *
 * 席位数一改就会真的增删席位，模式一换就会清空所有人的选将。这些都不该在拖动
 * 数字框的中途发生，所以草稿留在本地，按下确定才一次性落地。
 */
export async function confirmRoomSetup() {
  const draft = state.roomSetupDraft;
  if (!draft || !canEditRoomSetup()) {
    closeRoomSetup();
    return;
  }
  const nextMode = draft.mode;
  const nextSeatCount = Number.parseInt(draft.seatCount, 10) || 2;
  const nextRosterSize = nextMode === "random" && draft.randomRosterEdited
    ? Math.max(1, Number.parseInt(draft.randomRosterSize, 10) || 1)
    : undefined;
  const nextBpTeamSize = Number(draft.bpTeamSize) === 5 ? 5 : 3;
  const nextBpLevelCap = Math.max(1, Math.min(50, Number.parseInt(draft.bpLevelCap, 10) || nextBpTeamSize * 5));
  const nextBpShowWinCount = Boolean(draft.bpShowWinCount);
  const nextBpFormat = draft.bpFormat === "full" ? "full" : "tier";
  const nextBpTierPool = [...new Set((draft.bpTierPool || []).map(Number))].filter((level) => level >= 1 && level <= 10).sort((left, right) => left - right);
  const nextBpTierRounds = Math.max(1, Math.min(12, Number.parseInt(draft.bpTierRounds, 10) || 3));
  const nextBpRuleMode = draft.bpRuleMode === "fixed" ? "fixed" : "random";
  const nextBpFixedRule = String(draft.bpFixedRule || "none");
  const nextBpRulePool = [...new Set((draft.bpRulePool || []).map(String))];
  const nextHeroLimit = draft.heroLimitEnabled
    ? Math.max(1, Math.min(20, Number.parseInt(draft.heroLimit, 10) || 1))
    : 0;
  state.roomSetupOpen = false;
  state.roomSetupDraft = null;
  if (nextMode && nextMode !== state.room.mode) await setRoomMode(nextMode);
  if (["classic", "random", "bp"].includes(state.room?.mode) && nextSeatCount !== Number(state.room?.seat_count || 2)) {
    // Submit both edits together, even when the host typed the same value as the new default.
    await setRoomSeatCount(nextSeatCount, nextRosterSize);
  } else if (isRandomRoomMode() && nextRosterSize !== undefined && nextRosterSize !== randomRoomRosterSize()) {
    await setRandomRosterSize(nextRosterSize);
  }
  if (state.room?.mode === "bp" && (
    nextBpTeamSize !== Number(state.room?.bp?.team_size || 3)
    || nextBpLevelCap !== Number(state.room?.bp?.level_cap || 15)
    || nextBpShowWinCount !== Boolean(state.room?.bp?.show_win_count)
    || nextBpFormat !== (state.room?.bp?.format === "full" ? "full" : "tier")
    || nextBpTierPool.join(",") !== (state.room?.bp?.tier_pool || [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]).map(Number).sort((left, right) => left - right).join(",")
    || nextBpTierRounds !== Math.max(1, Math.min(12, Number(state.room?.bp?.tier_rounds) || 3))
    || nextBpRuleMode !== (state.room?.bp?.rule_mode === "fixed" ? "fixed" : "random")
    || nextBpFixedRule !== String(state.room?.bp?.fixed_rule || "none")
    || nextBpRulePool.join(",") !== (state.room?.bp?.rule_pool || []).map(String).join(",")
  )) {
    await setBpSettings({
      teamSize: nextBpTeamSize,
      levelCap: nextBpLevelCap,
      showWinCount: nextBpShowWinCount,
      format: nextBpFormat,
      tierPool: nextBpTierPool,
      tierRounds: nextBpTierRounds,
      ruleMode: nextBpRuleMode,
      fixedRule: nextBpFixedRule,
      rulePool: nextBpRulePool,
    });
  }
  if (state.room?.mode === "classic" && !nextHeroLimit) {
    await setRoomHeroLimit(draft.classicTeamSize, true);
  } else if (!["bp", "autochess"].includes(state.room?.mode) && nextHeroLimit !== Number(state.room?.hero_limit || 0)) {
    await setRoomHeroLimit(nextHeroLimit);
  }
  if (Boolean(draft.armyEnabled) !== Boolean(state.room?.army_enabled)) await setRoomArmyEnabled(draft.armyEnabled);
  const nextTurnTimeout = [0, 30, 60, 120].includes(Number.parseInt(draft.turnTimeout, 10))
    ? Number.parseInt(draft.turnTimeout, 10)
    : 0;
  if (state.room?.mode !== "autochess" && nextTurnTimeout !== Number(state.room?.turn_timeout_seconds ?? 0)) await setRoomTurnTimeout(nextTurnTimeout);
  const nextChessPrep = [0, 30, 45, 60, 90].includes(Number.parseInt(draft.chessPrep, 10))
    ? Number.parseInt(draft.chessPrep, 10)
    : 90;
  if (state.room?.mode === "autochess" && nextChessPrep !== Number(state.room?.chess_prep_seconds ?? 90)) {
    await setRoomChessPrep(nextChessPrep);
  }
  const clampBoard = (value) => Math.max(6, Math.min(100, Number.parseInt(value, 10) || 10));
  const nextWidth = clampBoard(draft.boardWidth);
  const nextHeight = clampBoard(draft.boardHeight);
  if (
    nextWidth !== Number(state.room?.board_width || 10)
    || nextHeight !== Number(state.room?.board_height || 10)
  ) {
    await setRoomBoardSize(nextWidth, nextHeight);
  }
  render();
}

export function updateRoomSetupDraft(field, value) {
  if (!state.roomSetupDraft) return;
  state.roomSetupDraft[field] = String(value);
  if (field === "randomRosterSize") state.roomSetupDraft.randomRosterEdited = Boolean(value);
}

function renderBpRules(draft) {
  const control = $("bp-rule-control");
  const ordinary = Number(draft.seatCount) > 2 ||
    state.room?.seats?.some(seat => Number(seat.player_id) <= Number(draft.seatCount) && Number(seat.team_id) > 2);
  $("bp-normal-field-note")?.classList.toggle("hidden", !ordinary);
  const visible = draft.mode === "bp" && !ordinary;
  control?.classList.toggle("hidden", !visible);
  if (!visible) return;
  const mode = draft.bpRuleMode === "fixed" ? "fixed" : "random";
  const modeSelect = $("bp-rule-mode");
  if (modeSelect && document.activeElement !== modeSelect) modeSelect.value = mode;
  const catalog = Array.isArray(state.room?.bp?.rule_catalog) ? state.room.bp.rule_catalog : [];
  const fixedField = $("bp-fixed-rule-field");
  if (fixedField) fixedField.classList.toggle("hidden", mode !== "fixed");
  const fixedSelect = $("bp-fixed-rule");
  if (fixedSelect && mode === "fixed" && document.activeElement !== fixedSelect) {
      fixedSelect.replaceChildren();
      catalog.forEach((rule) => {
        const option = document.createElement("option");
        option.value = rule.code;
        option.textContent = rule.name;
        fixedSelect.append(option);
      });
      if ([...fixedSelect.options].some((option) => option.value === draft.bpFixedRule)) {
        fixedSelect.value = draft.bpFixedRule;
      }
  }
  const pool = $("bp-rule-pool");
  if (!pool) return;
  pool.classList.toggle("hidden", mode !== "random");
  const selected = new Set((draft.bpRulePool || []).map(String));
  const poolKey = `${mode}|${catalog.map((rule) => `${rule.code}:${selected.has(rule.code) ? 1 : 0}`).join(",")}`;
  if (pool.dataset.viewKey === poolKey) return;
  pool.dataset.viewKey = poolKey;
  pool.replaceChildren();
  if (mode !== "random") return;
  catalog.forEach((rule) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = `bp-tier-chip${selected.has(rule.code) ? " is-on" : ""}`;
    chip.dataset.rule = rule.code;
    chip.setAttribute("aria-pressed", selected.has(rule.code) ? "true" : "false");
    chip.title = rule.description || rule.name;
    const title = document.createElement("strong");
    title.textContent = rule.name;
    chip.append(title);
    pool.append(chip);
  });
}

function renderBpTierPool(draft) {
  const host = $("bp-tier-pool");
  if (!host) return;
  if (draft.mode !== "bp" || draft.bpFormat !== "tier") {
    host.replaceChildren();
    host.dataset.viewKey = "";
    return;
  }
  const selected = new Set((draft.bpTierPool || []).map(Number));
  const seats = Math.max(2, Math.min(4, Number.parseInt(draft.seatCount, 10) || 2));
  const poolKey = [seats, state.heroes?.length, ...[...selected].sort((left, right) => left - right)].join(",");
  if (host.dataset.viewKey === poolKey) return;
  host.dataset.viewKey = poolKey;
  host.replaceChildren();
  const note = $("bp-pool-size-note");
  if (note) {
    const share = {2: "三分之一", 3: "一半", 4: "三分之二"}[seats];
    note.textContent = `${seats} 人局抽取约${share}的武将。所选等级优先保留每人至少一名，人数不足的等级跳过。`;
  }
  const counts = {};
  for (let level = 1; level <= 10; level += 1) counts[level] = 0;
  (state.heroes || []).forEach((hero) => {
    const level = Number(hero.level);
    if (counts[level] != null) counts[level] += 1;
  });
  for (let level = 1; level <= 10; level += 1) {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = `bp-tier-chip${selected.has(level) ? " is-on" : ""}`;
    chip.dataset.level = String(level);
    chip.setAttribute("aria-pressed", selected.has(level) ? "true" : "false");
    const title = document.createElement("strong");
    title.textContent = `${level} 点`;
    const count = document.createElement("small");
    count.textContent = counts[level] < seats ? `${counts[level]} 名 · 跳过` : `${counts[level]} 名`;
    chip.append(title, count);
    host.append(chip);
  }
}

// 设置尚未提交时，按席位顺序预览分配。大厅与选将窗始终使用服务端返回的名额。
function renderSeatAllocation(draft) {
  $("classic-team-size-control")?.classList.toggle("hidden", draft.mode !== "classic");
  $("random-roster-size-control")?.classList.toggle("hidden", draft.mode !== "random");
  if (!["classic", "random"].includes(draft.mode)) return;
  const count = Math.max(2, Math.min(4, Number.parseInt(draft.seatCount, 10) || 2));
  const layout = state.room.seat_layouts?.[count];
  const teams = new Map();
  for (let id = 1; id <= count; id++) {
    const team = layout?.teams?.[id - 1] ?? state.room.seats?.find(s => s.player_id === id)?.team_id
      ?? (id <= Math.ceil(count / 2) ? 1 : 2);
    if (!teams.has(team)) teams.set(team, []);
    teams.get(team).push(id);
  }
  const largest = Math.max(...Array.from(teams.values(), seats => seats.length));
  function describe(size, keepQuotas = false) {
    return Array.from(teams, ([team, seats]) => {
      const quotas = seats.map((id, i) => {
        const saved = keepQuotas ? state.room.seats?.find(s => s.player_id === id)?.random_quota : null;
        return saved ?? Math.floor(size / seats.length) + Number(i < size % seats.length);
      });
      return `${battleTeamLabel(team)} ${quotas.join(" + ")} 名`;
    }).join(" · ");
  }
  if (draft.mode === "random") {
    const input = $("random-roster-size-input");
    if (!draft.randomRosterEdited && layout) draft.randomRosterSize = String(layout.random_size);
    if (input && document.activeElement !== input) {
      input.max = String(state.room.max_random_roster_size || "");
      input.value = draft.randomRosterSize;
    }
    const hint = $("random-roster-size-hint");
    if (hint) {
      const size = Math.max(1, Number(draft.randomRosterSize) || 1);
      const unchanged = state.room.mode === "random" && count === state.room.seat_count && size === randomRoomRosterSize();
      hint.textContent = (size < largest ? "部分席位将没有武将。 " : "") + describe(size, unchanged)
        + (size === 1 ? " · 单将随机可能抽到偏辅助的武将。想练配合可选每队 2 至 3 名。" : "");
    }
    return;
  }
  const select = $("classic-team-size-select");
  if (!select) return;
  if (select.options && (select.options.length === 1 || select.dataset.teams !== String(teams.size))) {
    select.options.length = 1;
    select.dataset.teams = String(teams.size);
    for (let n = 1; n <= 20; n++) {
      select.add(new window.Option(`${teams.size === 2 ? n + "v" + n + " · " : ""}每队 ${n} 名`, String(n)));
    }
    select.add(new window.Option("自定每席上限", "seat"));
  }
  select.value = draft.classicTeamSize || "0";
  const hint = $("classic-team-size-hint");
  if (!hint) return;
  if (select.value === "seat") {
    hint.textContent = "各席使用相同上限，调低上限会从末尾移除超出的武将。";
    return;
  }
  const requested = Number(select.value);
  const size = Math.max(requested, largest);
  const prefix = requested && size > requested ? `为每席留 1 名，临时调整为每队 ${size} 名。 ` : requested ? "" : "建议分配，允许多选。 ";
  hint.textContent = prefix + describe(size);
}

export function renderRoomSetupDialog() {
  const modal = $("room-setup-dialog");
  if (!modal) return;
  const open = Boolean(state.roomSetupOpen && state.roomSetupDraft && canEditRoomSetup());
  modal.classList.toggle("hidden", !open);
  modal.setAttribute("aria-hidden", open ? "false" : "true");
  if (!open) {
    state.roomSetupOpen = false;
    state.roomSetupDraft = null;
    return;
  }
  const draft = state.roomSetupDraft;
  // 轮询会把这个函数再跑一遍。展开着的下拉不能重建，否则选项列表会在指针底下收回去。
  const modeSelect = $("room-mode-select");
  if (modeSelect && document.activeElement !== modeSelect) {
    modeSelect.replaceChildren();
    availableRoomModes()
      .filter((mode) => mode.code === "classic" || mode.code === "random")
      .forEach((mode) => {
        const option = document.createElement("option");
        option.value = mode.code;
        option.textContent = mode.name;
        modeSelect.append(option);
      });
    if (["classic", "random"].includes(draft.mode)) modeSelect.value = draft.mode;
  }
  const modeField = modeSelect?.closest("label");
  modeField?.classList.toggle("hidden", !["classic", "random"].includes(draft.mode));
  const seatCountInput = $("room-seat-count-input");
  if (seatCountInput) {
    seatCountInput.closest("label")?.classList.toggle("hidden", draft.mode === "autochess");
    seatCountInput.min = draft.mode === "autochess" ? "4" : "2";
    seatCountInput.max = draft.mode === "autochess" ? "8" : "4";
    seatCountInput.step = draft.mode === "autochess" ? "4" : "1";
    if (document.activeElement !== seatCountInput) seatCountInput.value = draft.mode === "autochess" && Number(draft.seatCount) !== 8 ? "4" : draft.seatCount;
  }
  renderSeatAllocation(draft);
  const bpFormat = draft.bpFormat === "full" ? "full" : "tier";
  const bpMode = draft.mode === "bp";
  $("setup-block-bp")?.classList.toggle("hidden", !bpMode);
  $("setup-block-rule")?.classList.toggle("hidden", !bpMode);
  $("setup-block-field")?.classList.toggle("hidden", false);
  $("room-army-switch")?.classList.toggle("hidden", draft.mode === "bp" || draft.mode === "autochess");
  $("room-turn-timeout-select")?.closest("label")?.classList.toggle("hidden", draft.mode === "autochess");
  $("room-chess-prep-field")?.classList.toggle("hidden", draft.mode !== "autochess");
  $("room-board-width-input")?.closest(".field")?.classList.toggle("hidden", false);
  $("bp-format-control")?.classList.toggle("hidden", draft.mode !== "bp");
  const bpFormatSelect = $("bp-format-select");
  if (bpFormatSelect && document.activeElement !== bpFormatSelect) bpFormatSelect.value = bpFormat;
  const tierPoolControl = $("bp-tier-pool-control");
  const tierMode = draft.mode === "bp" && bpFormat === "tier";
  tierPoolControl?.classList.toggle("hidden", !tierMode);
  $("bp-tier-rounds-control")?.classList.toggle("hidden", !tierMode);
  const tierRoundsInput = $("bp-tier-rounds-input");
  if (tierRoundsInput && document.activeElement !== tierRoundsInput) {
    tierRoundsInput.value = String(draft.bpTierRounds || 3);
  }
  renderBpRules(draft);
  renderBpTierPool(draft);
  $("bp-team-size-control")?.classList.toggle("hidden", draft.mode !== "bp" || bpFormat !== "full");
  const bpSizeSelect = $("bp-team-size-select");
  if (bpSizeSelect && document.activeElement !== bpSizeSelect) bpSizeSelect.value = draft.bpTeamSize;
  $("bp-level-cap-control")?.classList.toggle("hidden", draft.mode !== "bp" || bpFormat !== "full");
  const bpLevelCap = $("bp-level-cap-input");
  if (bpLevelCap && document.activeElement !== bpLevelCap) bpLevelCap.value = draft.bpLevelCap;
  $("bp-win-count-control")?.classList.toggle("hidden", draft.mode !== "bp");
  const bpShowWins = $("bp-show-win-count");
  if (bpShowWins) bpShowWins.checked = Boolean(draft.bpShowWinCount);
  const limitEnabled = $("room-hero-limit-enabled");
  if (limitEnabled) limitEnabled.checked = Boolean(draft.heroLimitEnabled);
  const limitControl = $("room-hero-limit-control");
  const limitInput = $("room-hero-limit-input");
  limitControl?.classList.toggle("hidden", ["bp", "autochess"].includes(draft.mode) || !draft.heroLimitEnabled);
  $("room-hero-limit-switch")?.classList.toggle("hidden", ["classic", "bp", "autochess"].includes(draft.mode));
  $("room-turn-timeout-select")?.closest("label")?.classList.toggle("hidden", draft.mode === "autochess");
  $("room-chess-prep-field")?.classList.toggle("hidden", draft.mode !== "autochess");
  $("room-board-width-input")?.closest(".field")?.classList.remove("hidden");
  $("room-army-switch")?.classList.toggle("hidden", draft.mode === "bp" || draft.mode === "autochess");
  const armyEnabled = $("room-army-enabled");
  if (armyEnabled) armyEnabled.checked = Boolean(draft.armyEnabled);
  if (limitInput && document.activeElement !== limitInput) {
    limitInput.value = draft.heroLimit;
  }
  const timeoutSelect = $("room-turn-timeout-select");
  if (timeoutSelect && document.activeElement !== timeoutSelect) {
    timeoutSelect.value = String(draft.turnTimeout ?? "0");
  }
  const prepSelect = $("room-chess-prep-select");
  if (prepSelect && document.activeElement !== prepSelect) {
    prepSelect.value = String(draft.chessPrep ?? "90");
  }
  const widthInput = $("room-board-width-input");
  if (widthInput && document.activeElement !== widthInput) {
    widthInput.value = String(draft.boardWidth || "10");
  }
  const heightInput = $("room-board-height-input");
  if (heightInput && document.activeElement !== heightInput) {
    heightInput.value = String(draft.boardHeight || "10");
  }
}

export function openHeroPicker(seatId) {
  const seat = seatById(seatId);
  if (!canConfigureSeat(seat)) return;
  setRoomEditSeat(seat.player_id);
  state.heroPickerSeatId = seat.player_id;
  state.heroSearchQuery = "";
  render();
  window.requestAnimationFrame?.(() => $("hero-search")?.focus());
}

export function closeHeroPicker() {
  state.heroPickerSeatId = null;
  render();
}

export function heroPickerSeat() {
  return seatById(state.heroPickerSeatId);
}

function heroSortValue(hero, key) {
  if (key === "name") return String(hero.name || "");
  if (key === "level") return Number(hero.level || 0);
  return Number(hero.stats?.[key] || 0);
}

/** 按名称搜索、按任一属性排序后的名单。 */
export function heroPickerList() {
  const query = String(state.heroSearchQuery || "").trim().toLowerCase();
  const key = String(state.heroSortKey || "name");
  const direction = state.heroSortDesc ? -1 : 1;
  return (state.heroes || [])
    .filter((hero) => !query || String(hero.name || "").toLowerCase().includes(query))
    .sort((left, right) => {
      const a = heroSortValue(left, key);
      const b = heroSortValue(right, key);
      if (typeof a === "string") return String(a).localeCompare(String(b), "zh-CN") * direction;
      // 数值相等时再按名称定序，否则同等级的一批人每次渲染的先后都可能不同。
      if (a !== b) return (a - b) * direction;
      return String(left.name || "").localeCompare(String(right.name || ""), "zh-CN");
    });
}

async function applyRecommendedRoster(rosterCode, seatId) {
  if (!hasRoom() || !state.playerToken) return;
  try {
    const payload = await fetchJson("/api/rooms/apply-recommended-roster", {
      method: "POST",
      body: JSON.stringify({
        room_id: state.room.room_id,
        player_token: state.playerToken,
        roster_code: rosterCode,
        seat_id: seatId != null ? Number(seatId) : undefined,
      }),
    });
    applyRoomPayload(payload, { preserveScreen: true });
    render();
  } catch (error) {
    reportRoomError(error.error || "应用推荐阵容失败。");
  }
}

function renderHeroPickerRosters(seat) {
  const host = $("hero-picker-rosters");
  if (!host) return;
  const rosters = state.onboarding?.recommended_rosters || [];
  host.replaceChildren();
  host.classList.toggle("hidden", !rosters.length);
  rosters.forEach((roster) => {
    const applied = rosterExactlyMatches(seat, roster.hero_codes);
    const limit = roomHeroLimit(seat);
    const overLimit = Boolean(limit && (roster.hero_codes || []).length > limit);
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = `hero-roster-chip${applied ? " is-applied" : ""}`;
    chip.textContent = roster.name;
    chip.title = overLimit
      ? `本席最多 ${limit} 名`
      : roster.hero_codes.map(heroName).join(" + ");
    chip.disabled = overLimit;
    chip.setAttribute("aria-pressed", applied ? "true" : "false");
    chip.addEventListener("click", () => {
      if (chip.disabled) return;
      applyRecommendedRoster(roster.code, seat.player_id);
    });
    host.append(chip);
  });
}

function renderHeroPickerList(seat) {
  const list = $("hero-picker-list");
  if (!list) return;
  const heroes = heroPickerList();
  const signature = JSON.stringify([
    seat.player_id,
    seatAtHeroLimit(seat),
    heroes.map((hero) => [hero.code, seatHeroCount(seat, hero.code)]),
  ]);
  if (list.dataset.heroPickerSignature === signature) return;
  list.dataset.heroPickerSignature = signature;
  hideHeroHover();
  list.replaceChildren();
  if (!heroes.length) {
    const empty = document.createElement("p");
    empty.className = "hero-picker__empty";
    empty.textContent = "没有匹配的武将。";
    list.append(empty);
    return;
  }
  heroes.forEach((hero) => {
    const count = seatHeroCount(seat, hero.code);
    const row = document.createElement("div");
    row.className = `hero-row${count > 0 ? " is-selected" : ""}`;
    row.dataset.heroCode = hero.code;

    // 一行一张标签：左边是名字和等级，右边是攻守速范魔。能按属性排序，
    // 就得让人在名单上直接看到这些数，不必先点进详情。
    const tag = document.createElement("button");
    tag.type = "button";
    tag.className = "hero-row__tag";
    tag.dataset.heroDetail = hero.code;
    const name = document.createElement("strong");
    name.className = "hero-row__name";
    name.textContent = hero.name;
    const level = createHeroLevelTag(hero.level);
    const stats = document.createElement("span");
    stats.className = "hero-row__stats";
    stats.textContent = heroStatLine(hero);
    tag.append(name, level, stats);
    tag.addEventListener("click", () => openHeroDetail(hero.code));
    bindHeroHover(tag, hero);

    const counter = document.createElement("div");
    counter.className = "hero-row__counter";
    const minus = document.createElement("button");
    minus.type = "button";
    minus.className = "hero-row__step";
    minus.textContent = "-";
    minus.setAttribute("aria-label", `减少 ${hero.name}`);
    minus.disabled = count <= 0;
    minus.addEventListener("click", () => selectRoomHero(hero.code, -1, seat.player_id));
    const value = document.createElement("span");
    value.className = "hero-row__count";
    value.textContent = String(count);
    const plus = document.createElement("button");
    plus.type = "button";
    plus.className = "hero-row__step";
    plus.textContent = "+";
    plus.setAttribute("aria-label", `增加 ${hero.name}`);
    plus.disabled = seatAtHeroLimit(seat);
    plus.addEventListener("click", () => selectRoomHero(hero.code, 1, seat.player_id));
    counter.append(minus, value, plus);

    row.append(tag, counter);
    list.append(row);
  });
}

export function renderHeroPicker() {
  const modal = $("hero-picker");
  if (!modal) return;
  const seat = heroPickerSeat();
  const open = canConfigureSeat(seat);
  modal.classList.toggle("hidden", !open);
  modal.setAttribute("aria-hidden", open ? "false" : "true");
  if (!open) {
    hideHeroHover();
    state.heroPickerSeatId = null;
    return;
  }
  const title = $("hero-picker-title");
  if (title) title.textContent = [seatIdentityLabel(seat), "选择武将", classicQuotaLabel(seat)].filter(Boolean).join(" · ");
  const search = $("hero-search");
  if (search && search.value !== state.heroSearchQuery) search.value = state.heroSearchQuery;
  const sort = $("hero-sort");
  if (sort) sort.value = String(state.heroSortKey || "name");
  const order = $("hero-sort-order");
  if (order) {
    order.textContent = state.heroSortDesc ? "降序" : "升序";
    order.setAttribute("aria-pressed", state.heroSortDesc ? "true" : "false");
  }
  renderHeroPickerRosters(seat);
  renderHeroPickerList(seat);
}

export function openHeroDetail(heroCode) {
  state.heroDetailCode = String(heroCode || "");
  render();
}

export function closeHeroDetail() {
  state.heroDetailCode = "";
  render();
}

function createHeroLevelTag(level) {
  const tag = document.createElement("span");
  tag.className = "hero-level-tag";
  tag.textContent = `Lv ${level}`;
  return tag;
}

function heroStatValues(hero) {
  const stats = hero?.stats || {};
  return [stats.attack, stats.defense, stats.speed, stats.attack_range, stats.mana]
    .map((value) => String(Number(value || 0)));
}

function heroStatLine(hero) {
  return heroStatValues(hero).join("  |  ");
}

function appendDetailLine(host, label, value) {
  const row = document.createElement("div");
  row.className = "hero-detail__row";
  const caption = document.createElement("span");
  caption.className = "hero-detail__label";
  caption.textContent = label;
  const body = document.createElement("span");
  body.className = "hero-detail__value";
  body.textContent = value;
  row.append(caption, body);
  host.append(row);
}

export function renderHeroDetail() {
  const modal = $("hero-detail");
  if (!modal) return;
  const hero = heroByCode(state.heroDetailCode);
  modal.classList.toggle("hidden", !hero);
  modal.setAttribute("aria-hidden", hero ? "false" : "true");
  const level = $("hero-detail-level");
  if (!hero) {
    level?.classList.add("hidden");
    return;
  }
  const title = $("hero-detail-title");
  if (title) title.textContent = hero.name;
  if (level) {
    level.textContent = `Lv ${hero.level}`;
    level.classList.remove("hidden");
  }
  const body = $("hero-detail-body");
  if (!body) return;
  body.replaceChildren();
  appendDetailLine(body, "定位", `${hero.role} / ${hero.attribute} / ${hero.race}`);
  appendDetailLine(
    body,
    "数值",
    `攻 ${hero.stats.attack} · 守 ${hero.stats.defense} · 速 ${hero.stats.speed} · 范 ${hero.stats.attack_range} · 魔 ${hero.stats.mana}`,
  );
  appendDetailLine(body, "技能", hero.raw_skill_text || "无");
  for (const [label, text] of traitLines(hero)) appendDetailLine(body, label, text);
  if (hero.weather_effect_text) appendDetailLine(body, "天气效果", hero.weather_effect_text);
}
