// Resolve only the current viewer's published options. A local option number
// can have an entirely different meaning in the next prompt.
import { actionSkillText } from './action-readability.js';
import { traitReadout } from './trait-text.js';

const kinds = {trait:"特性", skill:"技能", unit:"单位", effect:"效果"};

// Only collapse a complete, unrestricted integer percentage scale. Choices
// with gaps, special labels, or a disabled value retain individual buttons.
export function percentageChoices(entries) {
  return entries.length === 101 && entries.every((entry, index) =>
    !entry.disabled && entry.code === String(index) && entry.label === index + "%");
}

export function skillRemaining(skill) {
  const left = [];
  if (skill.cooldown_remaining > 0) left.push("冷却剩 " + skill.cooldown_remaining + " 个己方回合");
  if (Number.isFinite(skill.window_remaining_uses) && skill.window_active !== false) {
    left.push("本周期剩 " + skill.window_remaining_uses + " 次");
  }
  const split = skill.preview?.selection?.choices?.some(c => c.code === "free" || c.code === "paid");
  if (!split && !skill.extra_turn_uses_available && Number.isFinite(skill.max_uses_per_turn)
      && Number.isFinite(skill.uses_this_turn)) {
    left.push("本回合剩 " + Math.max(0, skill.max_uses_per_turn - skill.uses_this_turn) + " 次");
  }
  if (Number.isFinite(skill.max_uses_per_battle) && Number.isFinite(skill.uses_this_battle)) {
    const total = skill.max_uses_per_battle + (skill.additional_battle_uses || 0);
    left.push("本场剩 " + Math.max(0, total - skill.uses_this_battle) + " 次");
  }
  return left.join(" · ");
}

export function optionDetail(action, prompt) {
  if (action.kind !== "damage_choice") return action.choice_detail;
  const key = action.target_unit_id ?? action.stat_name;
  const options = prompt?.option_details;
  const info = options && Object.prototype.hasOwnProperty.call(options, key) ? options[key] : action.choice_detail;
  // A rescue/strike choice already explains what will happen to the unit.
  // Preserve that text, but omit generic "pick one" instructions.
  if (info && !info.description && action.description && action.description !== prompt?.action_name) {
    return {...info, description:action.description};
  }
  return info;
}

export function effectChoice(entry, action, unit) {
  if (!entry) return null;
  if (entry.choice_detail) return entry.choice_detail;
  const {original, supplement} = actionSkillText(action, unit);
  const name = entry.label || entry.name || entry.code;
  const template = action.preview?.selection?.choice_template;
  const effect = template?.replaceAll("{choice}", () => String(name));
  return {kind:"effect", name, source:action.name,
    description:entry.description || entry.effect_text || effect || original || supplement,
    reason:entry.disabled_reason || entry.reason};
}

// A copied skill is cast using the copy's costs and counters, even if the
// description comes from the visible original. Never borrow the donor's uses.
export function skillChoice(entry, source, wrapper) {
  if (!entry) return null;
  const actual = entry.action;
  const provided = entry.choice_detail || actual?.choice_detail;
  const original = source?.skills?.find(s => s.code === entry.code);
  const data = actual || original || entry;
  const text = actionSkillText(data);
  const sourceText = original && actionSkillText(original);
  const description = text.original || sourceText?.original || text.supplement || sourceText?.supplement;
  const cost = data.mana_cost_text || (Number.isFinite(data.mana_cost)
    ? (data.mana_cost ? "费 " + data.mana_cost + " 魔" : "不费魔") : "");
  const result = {
    kind:"skill", name:entry.name || data.name, source:source?.name, description,
    cost, remaining:skillRemaining(data), ...provided,
    reason:actual?.reason || actual?.disabled_reason || provided?.reason,
  };
  if (actual && wrapper === "mimic_skill") {
    result.cost = ["1 魔力点", result.cost].filter(Boolean).join(" + ");
  }
  return result;
}

export function unitChoice(unit) {
  if (!unit) return null;
  return {kind:"unit", name:unit.name, stats:unit.stats,
    skills:unit.skills?.map(skill => skillChoice(skill)),
    traits:traitReadout(unit).rows.map(row => ({name:row.label, description:row.source || row.description}))};
}

// The same reader is used by the action wheel, board choices and reactions.
// All names, sources and descriptions are untrusted game text.
export function choiceMarkup(detail, escape) {
  const text = value => escape(String(value ?? ""));
  const group = (label, list) => list == null ? "" : '<div class="choice-group"><b>' + label + '</b>' + (list || "　无") + '</div>';
  const item = entry => {
    const price = [entry.cost,entry.remaining].filter(Boolean).join(" · ");
    const body = entry.description || "";
    return '<p><strong>' + text(entry.name) + '</strong>'
      + (price ? '<small>' + text(price) + '</small>' : "")
      + (body && body !== entry.name ? '<span>' + text(body) + '</span>' : "") + '</p>';
  };
  const stats = detail.stats;
  const attributes = stats && [["攻",stats.attack],["守",stats.defense],["速",stats.speed],
    ["范",stats.range ?? stats.attack_range],["魔",stats.mana]].filter(([,v]) => v != null)
    .map(([k,v]) => '<span>' + k + ' <b>' + text(v) + '</b></span>').join("");
  const meta = [detail.cost, detail.remaining].filter(Boolean).join(" · ");
  const traits = detail.traits?.map((entry, index) => {
    // Summon templates may contain only printed text in a single name field.
    const numbered = /^特性\d+(?:、\d+)*$/.test(entry.name) || entry.name === "原文补充";
    return item(numbered ? entry : {name:"特性" + (index + 1), description:entry.description || entry.name});
  }).join("");
  const heading = detail.kind === "trait" ? "" : "<b>" + (kinds[detail.kind] || "选项") + "</b>";
  return '<div class="choice-info"><div class="choice-heading">' + heading
    + '<strong>' + text(detail.name) + '</strong></div>'
    + (detail.source ? '<div class="choice-source">来源　' + text(detail.source) + '</div>' : "")
    + (meta ? '<div class="choice-price">' + text(meta) + '</div>' : "")
    + (attributes ? '<div class="choice-stats">' + attributes + '</div>' : "")
    + (detail.description ? '<p class="choice-description">' + text(detail.description) + '</p>' : "")
    + group("技能",detail.skills?.map(item).join(""))
    + group("特性",traits)
    + (detail.reason ? '<div class="choice-reason">' + text(detail.reason) + '</div>' : "")
    + '</div>';
}
