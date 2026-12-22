// The server keeps a rolling log. Align the longest surviving suffix, even
// after the window fills. An unrelated snapshot is not an event history.
function addedLines(before, after) {
  if (!before || !after) return [];
  if (!before.length) return after;
  for (let n = Math.min(before.length, after.length); n > 0; n--) {
    const start = before.length - n;
    if (before[start] !== after[0]) continue;
    let i = 1;
    while (i < n && before[start + i] === after[i]) i++;
    if (i === n) return after.slice(n);
  }
  return [];
}

function present(unit, teamId) {
  return unit?.id && unit.name && unit.player_id != null && unit.alive !== false &&
    !unit.destroyed && !unit.banished && !unit.is_clone && !unit.is_army_soldier &&
    (unit.player_id === teamId || unit.stealth_revealed ||
      !unit.statuses?.some(s => s.name === "隐身" || s === "隐身")) &&
    unit.occupied_cells?.length !== 0 &&
    Number.isInteger(unit.position?.x) && Number.isInteger(unit.position?.y);
}

const immunityLines = new Map([
  ["物免，免疫普攻伤害和附带效果。", "的物免挡下了普攻和附加效果。"],
  ["处于物免状态。", "靠物免挡下了这次攻击。"],
  ["处于魔免状态。", "靠魔免挡下了这次技能。"],
  ["持有 8 个魔力点，免疫了技能伤害。", "攒满8点，免去了这次技能伤害。"],
  ["低于半血，免疫了技能伤害。", "血量低于一半，免去了这次技能伤害。"],
  ["免疫了技能伤害。", "免去了这次技能伤害。"],
]);

// Each receipt describes a different grant. The new holder must still have
// the skill in the public snapshot. A choice or a mimic declaration is not a grant.
const skillGrants = [
  [/^(.+) 从.+夺取已公开技能【(.+)】。$/, name => "用先知梦夺得「" + name + "」，第三个本人回合末归还。"],
  [/^(.+) 从.+取得【(.+)】一次使用权。$/, name => "借到一次「" + name + "」，出手前先看消耗。"],
  [/^(.+) 从.+取得【(.+)】，最多可用三次并附加破魔。$/, name => "借到「" + name + "」，最多用三次，还能破魔。"],
  [/^(.+) 受到技能伤害，习得【(.+)】。$/, name => "受伤后学会了「" + name + "」，这招能保留到本场结束。"],
  [/^(.+) 因读心术学会【(.+)】。$/, name => "用读心术学会了「" + name + "」，使用次数单独计算。"],
];

// A full evasion can spend and restore an attack between two polls. A zero
// counter on its own could just be an ordinary turn reset.
function resolvedAdvice(lines, byName, teamId, say) {
  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i];
    const reset = line.match(/^(.+) 的普攻被回避，本回合攻击次数重置。$/);
    if (reset) {
      const actor = byName.get(reset[1]);
      if (!actor || actor.attacks_used !== 0) continue;
      return say(actor, "attack", (who, enemy) =>
        who + "的普攻被完全回避，攻击次数已重置。" + (enemy ? "小心追击。" : "再看谁还在射程内。"));
    }
    const ward = line.match(/^(.+) 已使用过主动技能，本回合无法伤害 (.+)。$/);
    if (ward) {
      const source = byName.get(ward[1]), target = byName.get(ward[2]);
      if (!source || !target || source.player_id === target.player_id ||
          (source.player_id !== teamId && target.player_id !== teamId)) continue;
      return say(target, "support", (who, enemy, speaker) => {
        const from = source === speaker ? "我" : source.name;
        return from + "已用过主动技能，" + who + "的免伤特性挡下了这次伤害。" +
          (enemy ? "这回合换个目标。" : "");
      }, source);
    }
    for (const [pattern, hint] of skillGrants) {
      const grant = line.match(pattern);
      const holder = grant && byName.get(grant[1]);
      if (holder?.skills?.some(s => s.name === grant[2])) {
        return say(holder, "support", who => who + hint(grant[2]));
      }
    }
    for (const [reason, advice] of immunityLines) {
      if (!line.endsWith(" " + reason)) continue;
      const target = byName.get(line.slice(0, -reason.length - 1));
      if (target) return say(target, "support", (who, enemy) => who + advice + (enemy ? "先换个目标。" : ""));
    }
  }
  return null;
}

function copiedStatusAdvice(unit, old, say) {
  for (const status of unit.statuses || []) {
    if (!status.id || !old.statuses || old.statuses.some(s => s.id === status.id)) continue;
    if (status.name === "天眼借特性") {
      const number = Number.isInteger(status.trait_number) && status.trait_number > 0 ? status.trait_number : "";
      const label = status.trait_label || "特性" + number;
      return say(unit, "support", who =>
        who + "用天眼借到了目标的" + label + "，持续两个本人回合。");
    }
    if (status.name === "武装复制") {
      const copied = status.description?.match(/^本回合攻击变为 (.+)；复制普攻特性：(.+)。$/);
      if (!copied) continue;
      const traits = copied[2] === "无" ? "，没有复制到普攻特性" : "和普攻特性";
      return say(unit, "attack", who => who + "复制了" + copied[1] + "攻" + traits + "，只限本回合。");
    }
  }
  return null;
}

// These are the public codes of acting copies. A decoy, a failed placement
// or a unit merely returning from stealth must not announce a new copy.
const copyHints = new Map([
  ["mipa_copy", "本体和复制体共魔，相连时能合计守值。"],
  ["dragon_rider_copy", "本体和复制体各用各的魔。"],
  ["yokai_replica", "本体和复制体共用魔和每回合的技能次数。"],
  ...["seahorse_copy_unit", "corpse_knight_copy", "shadow_copy", "leopard_beast_copy", "hisoka_mirage"]
    .map(code => [code, "本体和复制体共用魔，留意双方的技能消耗。"]),
]);

function copyAdvice(units, before, lines, say) {
  const copies = units.filter(u => u.is_summon && copyHints.has(u.hero_code) && !before.has(u.id) &&
    lines.includes(u.name + " 被召唤到战场。"));
  const first = copies[0];
  if (!first) return null;
  const group = copies.filter(u => u.hero_code === first.hero_code &&
    u.player_id === first.player_id && u.owner_seat_id === first.owner_seat_id);
  const original = units.find(u => !u.is_summon && u.name === first.name &&
    u.player_id === first.player_id && u.owner_seat_id === first.owner_seat_id);
  return say(first, "support", who => who + "复制成功。" + copyHints.get(first.hero_code), original, group);
}

function growthAdvice(unit, old, say) {
  if (!Number.isFinite(old.mana_points) || old.mana_points >= 2 ||
      !Number.isFinite(unit.mana_points) || unit.mana_points < 2 ||
      !unit.skills?.some(s => s.code === "rock_grow")) return null;
  return say(unit, "support", (who, enemy) => who + "已有" + unit.mana_points + "个魔力点。巨大化要花2点，" +
    (enemy ? "卡住空地能限制扩张。" : "先给扩大的身体留足空地。"));
}

// Cooldown is only one condition. The two weather-dependent ultimates
// can still be unavailable after the counter has reached zero.
const cooldownHints = new Map([
  ["vitality_blast", "施放时必须身处天空圣域。"],
  ["seahorse_copy", "再次复制需要身处大海。"],
]);

function cooldownAdvice(unit, old, say) {
  const skill = unit.skills?.find(s => s.is_ultimate && s.code && s.name && s.cooldown_remaining === 0 &&
    old.skills?.some(p => p.is_ultimate && p.id === s.id && p.code === s.code && p.cooldown_remaining > 0));
  if (!skill) return null;
  return say(unit, "support", who =>
    who + "的大招「" + skill.name + "」冷却结束。" + (cooldownHints.get(skill.code) || "留意施放条件。"));
}

export function eventAdvice(previousBattle, battle, teamId, seatId) {
  if (!previousBattle?.units || !battle?.units || teamId == null || seatId == null ||
      battle.winner != null || battle.turn_number < previousBattle.turn_number) return null;
  const units = battle.units.filter(u => present(u, teamId));
  const speakers = units.filter(u => !u.is_summon && u.hero_code && u.player_id === teamId &&
    (u.owner_seat_id == null || u.owner_seat_id === seatId));
  if (!speakers.length) return null;
  const active = speakers.find(u => u.id === (battle.control_handoff_unit_id || battle.active_turn_unit_id));
  function say(subject, tone, describe, partner, marked = [subject]) {
    const speaker = [subject, partner].find(u => speakers.includes(u)) || active || speakers[0];
    const enemy = subject.player_id !== teamId;
    const who = subject === speaker ? "我" : (enemy ? "敌方" : "我方") + subject.name;
    const cells = marked.flatMap(u => u.occupied_cells?.length ? u.occupied_cells : [u.position]);
    return {text:describe(who, enemy, speaker), cells, tone:enemy ? "danger" : tone, speakerId:speaker.id};
  }

  const before = new Map(previousBattle.units.map(u => [u.id, u]));
  const lines = addedLines(previousBattle.logs, battle.logs);
  if (lines.length) {
    // A namesake who left the board during resolution is still ambiguous.
    const byName = new Map();
    for (const unit of battle.units) {
      byName.set(unit.name, !byName.has(unit.name) && present(unit, teamId) ? unit : null);
    }
    for (const unit of previousBattle.units) {
      if (byName.get(unit.name)?.id !== unit.id) byName.delete(unit.name);
    }
    const result = resolvedAdvice(lines, byName, teamId, say) || copyAdvice(units, before, lines, say);
    if (result) return result;
  }
  for (const check of [copiedStatusAdvice, growthAdvice, cooldownAdvice]) {
    for (const unit of units) {
      const old = before.get(unit.id);
      if (!present(old, teamId) || old.player_id !== unit.player_id || old.hero_code !== unit.hero_code) continue;
      const result = check(unit, old, say);
      if (result) return result;
    }
  }
  return null;
}
