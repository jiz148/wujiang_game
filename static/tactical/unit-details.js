// The unit being read can differ from the actor whose action is staged.
import { $ } from '../core/dom.js';
import { attachmentLinks, bundleFor, viewerTeamId } from '../core/net.js';
import { state } from '../core/state.js';
import { actionSkillText } from './action-readability.js';
import { traitReadout } from './trait-text.js';
import { battleSeatLabel } from './teams.js';
import { trimNumber } from './vfx.js';
import { pointStrip, pointTotals, pointValue, visibleEffects } from './unit-points.js';

function detailNode(tag, className, text = "") {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function detailMeter(label, value, max, unlimited = false) {
  const mana = label === "魔";
  const meter = detailNode("div", "selected-card__meter" + (mana ? " is-mana" : ""));
  const bar = detailNode("div", "selected-card__bar");
  bar.setAttribute("aria-hidden", "true");
  const fill = detailNode("i", "");
  const width = max > 0 ? Math.min(100, Math.max(0, 100 * value / max)) + "%" : "0%";
  fill.style.width = mana ? width : "var(--hp-live, " + width + ")";
  bar.append(fill);
  meter.append(detailNode("span", "", label), bar,
    detailNode("b", "", trimNumber(value) + " / " + (unlimited ? "∞" : trimNumber(max))));
  return meter;
}

function detailOverview(unit, side, owner, reload, inspectId) {
  const header = detailNode("header", "unit-details-head");
  const who = detailNode("div", "selected-card__who");
  const seat = battleSeatLabel(unit.player_id, unit);
  who.append(detailNode("strong", "", unit.name),
    detailNode("span", "", [side, seat, owner].filter(Boolean).join(" · ")));
  header.append(who, detailNode("span", "hero-level-tag", "Lv " + trimNumber(unit.level ?? 1)));
  const profile = [unit.role, unit.race, unit.attribute].filter(Boolean);
  if (unit.occupied_cells?.length > 1) profile.push("占 " + unit.occupied_cells.length + " 格");
  const stats = unit.stats || {};
  const base = unit.base_stats || {};
  const mana = unit.mana ?? stats.mana ?? 0;
  const cap = unit.max_mana ?? stats.max_mana ?? base.mana ?? mana;
  const vitals = detailNode("div", "unit-details-vitals");
  vitals.append(detailNode("div", "unit-details-profile", profile.join(" · ")),
    detailMeter("血", unit.hp, unit.max_hp), detailMeter("魔", mana, cap, unit.unbounded_mana));
  const line = detailNode("div", "unit-details-stats");
  for (const [label, key] of [["攻","attack"], ["守","defense"], ["速","speed"], ["范","attack_range"], ["魔","mana"]]) {
    const value = key === "mana" ? cap : stats[key] ?? base[key];
    const delta = base[key] != null ? value - base[key] : 0;
    const cell = detailNode("div", delta > 0 ? "is-buffed" : delta < 0 ? "is-reduced" : "");
    const score = key === "mana" && unit.unbounded_mana ? "∞" : value == null ? "—" : trimNumber(value);
    cell.append(detailNode("span", "", label), detailNode("b", "", score));
    if (delta && score !== "∞") cell.title = "基础 " + trimNumber(base[key]) + " · 当前 " + score;
    line.append(cell);
  }
  vitals.append(line);
  const counters = detailNode("div", "unit-details-counters");
  for (const [label, value] of [["固定盾",unit.shields], ["临时盾",unit.temporary_shields],
    ["闪避",unit.dodge_charges]]) {
    const item = detailNode("span", "", label + " ");
    item.append(detailNode("b", "", trimNumber(value)));
    counters.append(item);
  }
  vitals.append(counters);
  const points = pointTotals(visibleEffects(unit));
  if (points.length) vitals.append(pointStrip(points, inspectId));
  if (reload) vitals.append(detailNode("div", "", "装填 · " + reload));
  if (unit.body_cell_health?.length) {
    vitals.append(detailNote("hp", "逐格生命", unit.body_cell_health.map(c =>
      "(" + c.x + "," + c.y + ") " + trimNumber(c.hp) + "/" + trimNumber(c.max_hp)).join(" · ")));
  }
  return [header, vitals];
}

function detailNote(key, title, text) {
  const note = detailNode("details", "unit-details-note");
  note.dataset.note = key;
  note.append(detailNode("summary", "", title), detailNode("p", "", text));
  return note;
}

function detailSection(key, title) {
  const section = detailNode("section", "unit-details-section");
  section.dataset.section = key;
  const heading = detailNode("h3", "", title);
  heading.tabIndex = -1;
  section.append(heading);
  return section;
}

function detailStatuses(unit, inspectId) {
  const section = detailSection("effects", "当前状态");
  const effects = visibleEffects(unit);
  if (inspectId) {
    const link = detailNode("button", "ghost status-link", "状态来源与技能");
    link.type = "button";
    link.dataset.inspectStatus = inspectId;
    section.firstElementChild.append(link);
  }
  if (unit.banished) {
    const left = unit.banish_turns_remaining;
    section.append(detailNode("p", "", left > 0 ? "消失 · 剩余 " + left + " 回合" : "消失"));
  }
  if (!unit.banished && !effects.length) section.append(detailNode("p", "unit-details-muted", "暂无附加状态"));
  for (const [index, status] of effects.entries()) {
    const effect = typeof status === "string" ? {name: status} : status;
    const row = detailNode("article", "unit-details-effect");
    const raw = effect.status_id && unit.statuses?.find(s => s.id === effect.status_id);
    const stacks = effect.count || effect.stacks || raw?.stacks;
    const name = effect.counter ? effect.counter.name + " " + pointValue(effect.counter)
      : (effect.name || "状态") + (stacks > 1 ? " ×" + stacks : "");
    row.append(detailNode("strong", "", name));
    if (effect.description) row.append(detailNode("p", "", effect.description));
    // A blank public clock may denote a conditional expiry. Only old snapshots
    // without status_effects use the legacy duration fields.
    let duration = effect.duration_text;
    if (!unit.status_effects?.length && !duration) {
      if (effect.remaining_enemy_ends != null) duration = "剩余 " + effect.remaining_enemy_ends + " 个敌方回合末";
      else if (effect.duration > 0) duration = "剩余 " + effect.duration + " 轮";
    }
    if (duration) row.append(detailNode("div", "unit-clock", duration));
    const source = effect.source || [effect.source_unit_name, effect.source_skill].filter(Boolean).join(" · ");
    const origin = effect.counter?.name === "魔力点" ? "获取途径 · " : "来源 · ";
    if (effect.source_text) {
      row.append(detailNote("effect-" + (effect.status_id ?? index), origin + (source || effect.name), effect.source_text));
    } else if (source) row.append(detailNode("div", "unit-details-source", origin + source));
    section.append(row);
  }
  if (unit.weather_effect_text) section.append(detailNode("p", "", "天气效果 · " + unit.weather_effect_text));
  return section;
}

// A response option describes one use of a skill. Its timing can differ
// from the skill's own timing, notably when an active skill can also react.
function skillCategory(skill) {
  const timing = skill.timing || (skill.passive === true ? "passive" : skill.passive === false ? "active" : "");
  if (timing === "instant") return "instant";
  if (timing === "active") return ["reaction","passive","instant"].includes(skill.reaction_timing) ? "dual" : "active";
  if (timing === "reaction" || timing === "passive") return "passive";
  return "";
}

function abilityText(row, key, original, description) {
  const text = original || description;
  if (!text) return;
  const copy = detailNode("p", "unit-details-copy");
  copy.append(detailNode("span", "unit-details-label", original ? "原文" : "说明"), detailNode("span", "", text));
  row.append(copy);
  if (original && description && original !== description) {
    row.append(detailNote(key, "实战补充", description));
  }
}

// Some skills only appear after a form change.
function sourceNote(label, text, entries) {
  const note = detailNote(label, "完整" + label + "原文", text);
  const compact = value => value.replace(/[\s；;]/g, "").replace(/。$/, "");
  if (compact(text) !== compact(entries.map(entry => entry.source_fragment || "").join(""))) {
    note.open = true;
  }
  return note;
}

function skillFilters(panel, rows, fullText) {
  const group = detailNode("div", "unit-skill-filters");
  group.setAttribute("role", "group");
  group.setAttribute("aria-label", "筛选技能，随时使用的技能在主动和被动中均显示");
  const buttons = [];
  const matches = (category, filter) => filter === "all" || category === filter || category === "instant" || category === "dual";
  const select = filter => {
    panel.dataset.skillFilter = filter;
    for (const button of buttons) button.setAttribute("aria-pressed", String(button.dataset.filter === filter));
    for (const row of rows) row.hidden = !matches(row.dataset.category, filter);
    if (fullText) fullText.hidden = filter !== "all";
  };
  for (const [filter, label] of [["all","全部"], ["active","主动"], ["passive","被动"]]) {
    const count = rows.filter(row => matches(row.dataset.category, filter)).length;
    const button = detailNode("button", "", label);
    button.type = "button";
    button.append(detailNode("span", "", String(count)));
    button.dataset.filter = filter;
    button.disabled = !count;
    button.onclick = () => {
      // Only jump back to the first match when the heading is scrolled away.
      const heading = group.parentElement?.firstElementChild.getBoundingClientRect();
      if (heading && heading.bottom < group.getBoundingClientRect().top - 1) {
        panel.scrollTop += heading.top - group.getBoundingClientRect().top;
      }
      select(filter);
    };
    buttons.push(button);
    group.append(button);
  }
  select(buttons.find(b => !b.disabled && b.dataset.filter === panel.dataset.skillFilter)?.dataset.filter || "all");
  return group;
}

function detailAbilities(panel, unit, skills) {
  const abilities = detailSection("skills", "技能");
  const traits = detailSection("traits", "特性");
  for (const section of [abilities, traits]) {
    section.firstElementChild.append(detailNode("span", "unit-details-subject", unit.name));
  }
  const labels = {active:"主动", passive:"被动", instant:"随时使用", dual:"主动 / 被动"};
  const rows = [];
  for (const [index, skill] of skills.entries()) {
    const row = detailNode("article", "unit-details-skill" + (skill.selected ? " is-current" : ""));
    row.dataset.category = skill.category;
    const title = detailNode("div", "unit-ability-title");
    title.append(detailNode("strong", "", skill.title || skill.name));
    if (skill.category) title.append(detailNode("span", "unit-skill-type", labels[skill.category]));
    row.append(title);
    const info = [skill.ultimate ? "大招" : "", skill.resources ?? skill.meta, skill.timing].filter(Boolean).join(" · ");
    if (info) row.append(detailNode("div", "unit-details-meta", info));
    if (skill.reason) row.append(detailNode("div", "unit-blocked", skill.reason));
    abilityText(row, "skill-" + (skill.code || index), skill.original, skill.supplement);
    rows.push(row);
  }
  const skillText = unit.raw_skill_text && unit.raw_skill_text !== "无" ? unit.raw_skill_text : "";
  if (rows.length) {
    const full = skillText ? sourceNote("技能", skillText, unit.skills) : null;
    abilities.append(skillFilters(panel, rows, full), ...rows);
    if (full) abilities.append(full);
  } else abilities.append(detailNode("p", "", skillText || "无"));
  const entries = traitReadout(unit).rows;
  for (const {trait, number, label, source, description} of entries) {
    const row = detailNode("article", "unit-details-trait");
    if (number) row.dataset.traitNumber = String(number);
    row.append(detailNode("strong", "", label));
    const used = trait?.revivals;
    const left = trait?.revivals_remaining;
    if (Number.isInteger(used) && used >= 0 && Number.isInteger(left) && left >= 0) {
      row.append(detailNode("span", "unit-details-meta", `　复活 ${used}/${used + left}`));
    }
    row.append(detailNode("p", "unit-details-copy", source || description || "暂无原文"));
    traits.append(row);
  }
  if (!entries.length) traits.append(detailNode("p", "", "无"));
  return [abilities, traits];
}

// Keep open rules and scroll position through room polls, including a live HP
// update. Switching the inspected unit always returns to its own heading.
const lastDetailView = new WeakMap();
export function renderUnitDetails(unit, {tone, reload, describe, embeddedPanel, inspectRelated} = {}) {
  const panel = embeddedPanel || $("selected-card");
  if (!panel || !unit) return;
  const viewer = viewerTeamId();
  const side = viewer == null ? "" : Number(viewer) === Number(unit.player_id) ? "己方" : "敌方";
  const seats = (state.room?.seats || []).filter(seat => Number(seat.team_id) === Number(unit.player_id));
  const owner = (unit.owner_seat_id ? seats.find(seat => Number(seat.player_id) === Number(unit.owner_seat_id))
    : seats.length === 1 ? seats[0] : null)?.name;
  const actions = bundleFor(unit.id)?.actions?.actions || [];
  const skills = (unit.skills || []).map(skill => {
    const live = actions.find(action => action.kind === "skill" && action.code === skill.code && action.name === skill.name);
    const action = live ? {...skill, ...live, timing:skill.timing} : skill;
    const info = describe ? describe(action, unit) : {name: skill.name,
      code: skill.code, meta: skill.mana_cost_text};
    const reason = live?.disabled_reason || (action.cooldown_remaining > 0 ? "冷却剩余 " + action.cooldown_remaining + " 轮" : "");
    const {original, supplement} = actionSkillText(skill);
    return {...info, reason, original, title: !original && skill.source_fragment?.trim(),
      supplement: supplement || (!original ? info.supplement : ""),
      category:skillCategory(skill), ultimate:skill.is_ultimate || skill.max_uses_per_battle === 1,
      selected: !embeddedPanel && state.selectedUnitId === unit.id && state.selectedActionCode === skill.code};
  });
  const comparing = unit.id !== state.selectedUnitId;
  panel.className = "selected-card unit-details " + (tone || "is-neutral") + (comparing ? " is-inspecting" : "");
  const same = panel.dataset.unitId === unit.id;
  const links = !embeddedPanel && inspectRelated ? attachmentLinks(unit) : [];
  const view = JSON.stringify([unit, side, owner, reload, skills, links]);
  if (same && lastDetailView.get(panel) === view && panel.childElementCount) return;
  if (!same) delete panel.dataset.skillFilter;
  const open = new Map(same ? [...panel.querySelectorAll("details")].map(d => [d.dataset.note, d.open]) : []);
  const scroll = same ? panel.scrollTop : 0;
  panel.dataset.unitId = unit.id;
  const nav = detailNode("nav", "unit-details-nav");
  nav.setAttribute("aria-label", "武将资料");
  const inspectId = !embeddedPanel && unit.position && !unit.banished ? unit.id : null;
  const effects = detailStatuses(unit, inspectId);
  const abilities = detailAbilities(panel, unit, skills);
  const sections = [effects, ...abilities];
  const group = detailNode("div", "unit-details-abilities");
  group.append(...abilities);
  for (const [i, label] of ["概况", "状态", "技能", "特性"].entries()) {
    const button = detailNode("button", "", label);
    button.type = "button";
    button.onclick = () => {
      if (!i) { panel.scrollTop = 0; return; }
      const heading = sections[i - 1].firstElementChild;
      panel.scrollTop += heading.getBoundingClientRect().top - panel.getBoundingClientRect().top - nav.offsetHeight - panel.clientTop;
      heading.focus({preventScroll: true});
    };
    nav.append(button);
  }
  panel.onkeydown = event => {
    if (event.key === "Enter" || event.key === " ") event.stopPropagation();
  };
  const overview = detailOverview(unit, side, owner, reload, inspectId);
  for (const link of links) {
    const button = detailNode("button", "unit-attachment-link");
    button.type = "button";
    button.append(detailNode("span", "", link.role + " · " + link.name), detailNode("b", "", "查看 ›"));
    button.onclick = () => inspectRelated(link.id);
    overview.push(button);
  }
  panel.replaceChildren(...overview, nav, effects, group);
  for (const note of panel.querySelectorAll("details")) {
    if (open.has(note.dataset.note)) note.open = open.get(note.dataset.note);
  }
  panel.scrollTop = scroll;
  lastDetailView.set(panel, view);
}
