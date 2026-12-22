// Read only this hit's public recipients. Responders can be unrelated allies.
import { unitById } from '../core/net.js';
import { state } from '../core/state.js';
import { renderUnitDetails } from './unit-details.js';
import { traitReadout } from './trait-text.js';
import { publicEffects } from './unit-status.js';
import { pointTotals } from './unit-points.js';
import { trimNumber } from './vfx.js';
import { actionWithSkillDetails } from './action-readability.js';

export function chainTargets(action) {
  const ids = action?.reaction_target_unit_ids ?? action?.target_unit_ids ?? [];
  return [...new Set(ids)].map(unitById).filter(Boolean);
}

// A rider can answer for a mount. The preview, not the responding portrait
// or the list of units covered by the incoming area, owns the recipient.
export function shieldChoice(action, actor) {
  if (!actor || action?.kind !== "skill" || action.unit_id !== actor.id) return null;
  const skill = actionWithSkillDetails(action, actor);
  if (!(skill.temporary_shield_gain > 0 || skill.shield_gain > 0)) return null;
  const preview = action.preview;
  const ids = preview?.target_unit_ids;
  if (!ids?.length || ids.some(id => !unitById(id))) return null;
  const limit = preview.selection?.max_targets;
  if (ids.length > 1) {
    const cap = limit && limit < ids.length ? " · 最多选 " + limit + " 人" : "";
    return {label:"可保护 " + ids.length + " 人" + cap};
  }
  const unit = unitById(ids[0]);
  const self = unit.id === actor.id;
  const mount = unit.id === actor.mounted_on_unit_id;
  const label = self ? "本次只护自己" : (mount ? "保护坐骑 · " : "保护队友 · ") + unit.name;
  const effect = mount && action.code === "protection" && skill.shield_gain > 0
    ? "这次由坐骑承受攻击，坐骑获得 " + skill.shield_gain + " 层护盾，持续到回合结束。" : "";
  return {label, unit, self, effect, fixed:!preview.requires_target};
}

// For skills with no declared pierce estimate, quote the *public* trait.
// Keywords only select text to read. They never infer a hit or a damage value.
export function shieldTraitNote(queued) {
  if (queued?.action_type !== "skill" || !queued.actor_id) return "";
  const unit = unitById(queued.actor_id);
  const row = unit && traitReadout(unit).rows.find(r => /破盾|破魔|穿盾/.test(r.trait?.name));
  return row ? ["发起方" + row.label, row.source || row.description].filter(Boolean).join(" · ") : "";
}

// Stage one unambiguous recipient after an explicit click. Never retain a
// previous choice, pick a teammate, or spend mana without confirmation.
export function shieldSelfPick(action, actor, chain) {
  if (state.room?.tutorial?.lesson_id || chain?.queued_action?.action_type !== "attack"
      || !unitById(chain.queued_action.actor_id)) return "";
  const choice = shieldChoice(action, actor);
  const preview = action?.preview;
  if (!choice?.unit || choice.unit.id !== actor.id || choice.fixed || actor.is_clone || actor.mounted_on_unit_id
      || !actor.position || actor.banished || actor.alive === false || actor.cannot_be_targeted
      || chain.current_unit_id !== actor.id
      || !chainTargets(chain.queued_action).some(u => u.id === actor.id)
      || preview.selection?.mode !== "multi_unit" || preview.selection.min_targets !== 1
      || preview.selection.max_targets !== 1 || preview.selection.directions?.length
      || action.effect_source_options?.length || preview.payment_options?.length || action.available === false
      || preview.shield_break?.[actor.id]) return "";
  return actor.id;
}

// A checkmark is a staged recipient, never a claim that a hit was prevented.
// Other reactions, rolls and damage modifiers are still unresolved.
export function responseTargets(action, actor, ids) {
  const picked = new Map();
  if (!action || !actor || action.unit_id !== actor.id) return picked;
  const skill = actionWithSkillDetails(action, actor);
  const allowed = new Set(action.preview?.target_unit_ids || []);
  for (const id of ids) {
    const unit = allowed.has(id) && unitById(id);
    if (!unit) continue;
    const hit = action.preview.shield_break?.[id];
    const clone = skill.temporary_shield_gain > 0 && unit.is_clone;
    const label = clone ? "分身风险" : hit ? "破盾风险"
      : skill.temporary_shield_gain > 0 ? "临盾 +" + trimNumber(skill.temporary_shield_gain)
      : skill.shield_gain > 0 ? "护盾 +" + trimNumber(skill.shield_gain) : "";
    const detail = clone ? "分身可能消散" : Number.isFinite(hit?.damage)
      ? label + " · 预计基础伤害 " + trimNumber(hit.damage) : label;
    picked.set(id, {label, detail, risk:Boolean(hit || clone)});
  }
  return picked;
}

const score = n => n == null ? "—" : trimNumber(n);

function chainMana(unit) {
  const cap = unit.unbounded_mana ? "∞" : score(unit.max_mana ?? unit.stats?.max_mana ?? unit.base_stats?.mana);
  return score(unit.mana ?? unit.stats?.mana) + "/" + cap;
}

export function chainSourceStats(action) {
  // The original declaration stays the same as responders and targets change.
  // A redacted actor must not be identified through the declaration payload.
  const source = action?.actor_id && unitById(action.actor_id);
  if (!source) return null;
  const declared = action.payload?.declared_source_attack;
  const attack = Number.isFinite(declared) ? declared : source.stats?.attack ?? source.base_stats?.attack;
  return {attack:score(attack), mana:chainMana(source)};
}

export function targetMarks(unit) {
  const effects = publicEffects(unit);
  const marks = [];
  const shields = unit.total_shields ?? ((unit.shields || 0) + (unit.temporary_shields || 0));
  if (shields > 0) marks.push(["盾 " + trimNumber(shields), "guard"]);
  if (unit.dodge_charges > 0) marks.push(["闪 " + trimNumber(unit.dodge_charges), "guard"]);
  for (const effect of effects) {
    if (effect.counter || (shields && effect.flags?.includes("total_shields"))
        || (unit.dodge_charges && effect.flags?.includes("dodge_charges"))) continue;
    const label = effect.tone === "other" || effect.tone === "harm" ? effect.name : effect.text;
    const count = effect.count || effect.stacks;
    marks.push([label + (count > 1 && effect.tone !== "buff" ? " ×" + count : ""), effect.tone]);
  }
  for (const point of pointTotals(effects)) {
    if (point.value > 0) marks.push([(point.short || point.name) + " " + trimNumber(point.value), "counter"]);
  }
  return marks;
}

function span(cls, text) {
  const el = document.createElement("span");
  el.className = cls;
  el.textContent = text;
  return el;
}

function updateSummary(button, unit) {
  const defense = score(unit.stats?.defense ?? unit.base_stats?.defense);
  const mana = chainMana(unit);
  const marks = targetMarks(unit);
  const key = JSON.stringify([unit.id, unit.name, defense, mana, marks]);
  if (button.dataset.view === key) return;
  button.dataset.view = key;
  button.setAttribute("aria-label", [unit.name, "守 " + defense, "剩余魔 " + mana,
    marks.length ? marks.map(m => m[0]).join("、") : "无附加状态", "查看详情"].join("，"));
  const badges = span("cr-marks", "");
  if (!marks.length) badges.append(span("cr-clear", "无状态"));
  for (const [text, tone] of marks.slice(0, 3)) badges.append(span("cr-mark tone-" + tone, text));
  if (marks.length > 3) badges.append(span("cr-more", "+" + (marks.length - 3)));
  button.replaceChildren(span("cr-guard", "守 " + defense), span("cr-mana", "魔 " + mana),
    badges, span("cr-open", "详情 ›"));
}

export function renderChainTargets(panel, targets, reset, detailOptions, picked = new Map()) {
  const box = panel.querySelector(".cr-targets");
  const select = box.querySelector("select");
  const button = box.querySelector(".cr-target-summary");
  const reader = panel.querySelector(".cr-reader");
  const back = reader.querySelector(".cr-back");
  const embeddedPanel = reader.querySelector("#chain-unit-details");
  const close = () => {
    reader.hidden = true;
    button.setAttribute("aria-expanded", "false");
  };
  if (reset || (select.value && !targets.some(u => u.id === select.value))) {
    close();
    embeddedPanel.replaceChildren();
    delete embeddedPanel.dataset.unitId;
    select.value = targets[0]?.id || "";
  }
  box.hidden = !targets.length;
  const key = JSON.stringify(targets.map(u => [u.id, u.name, u.position, picked.get(u.id)?.detail]));
  // Follow a new board pick once. Polling must leave a manually inspected
  // target alone, even when the user opens its full details in the interim.
  const lastPick = [...picked.keys()].filter(id => targets.some(u => u.id === id)).at(-1) || "";
  const follow = reader.hidden && lastPick && (reset || select.dataset.pick !== lastPick);
  select.dataset.pick = lastPick;
  if (select.dataset.list !== key) {
    const previous = select.value;
    select.dataset.list = key;
    select.replaceChildren(...targets.map((u, i) => {
      const option = document.createElement("option");
      option.value = u.id;
      const duplicate = targets.some(other => other !== u && other.name === u.name);
      const cell = u.position;
      const name = !duplicate ? u.name : u.name + (cell
        ? "（" + (cell.x + 1) + "，" + (cell.y + 1) + "）" : " · " + (i + 1));
      const forecast = picked.get(u.id);
      option.textContent = forecast ? "✓ " + [name, forecast.label].filter(Boolean).join(" · ") : name;
      if (forecast?.detail) option.title = forecast.detail;
      return option;
    }));
    if (targets.some(u => u.id === previous)) select.value = previous;
    select.parentElement.hidden = targets.length < 2;
  }
  if (box.hidden) return;
  if (follow) select.value = lastPick;
  const update = () => {
    const unit = unitById(select.value);
    if (!unit) return close();
    updateSummary(button, unit);
    if (!reader.hidden) renderUnitDetails(unit, {...detailOptions?.(unit), embeddedPanel});
  };
  select.onchange = update;
  button.onclick = () => {
    reader.hidden = false;
    button.setAttribute("aria-expanded", "true");
    update();
    back.focus({preventScroll:true});
  };
  back.onclick = () => {
    close();
    button.focus({preventScroll:true});
  };
  update();
}
