// Slots 0–2 are ways to play, 3–5 are ways to respond. Keys are public roster codes,
// never names (forms, aliases and two heroes with similar names must stay distinct).
import core from './core.js';
import early from './early.js';
import middle from './middle.js';
import late from './late.js';
import final from './final.js';

const lines = {...core, ...early, ...middle, ...late, ...final};

// Use only public data from this player's snapshot. Never simulate an action to
// choose a tip. These three authored slots can be paired with a live preview.
function focus(unit, enemy, actor, tips, speaker) {
  const code = unit.hero_code;
  if (enemy) {
    if (code === "ellie" && actor && unit.traits?.some(t => t.name === "技能后免伤")) {
      if (actor.performed_active_skill) {
        tips[0] = (speaker === actor ? "我" : actor.name) + "已用过主动技能，只要艾莉的特性仍生效，这回合就伤不到她。";
      } else if (speaker === actor && actor.attacks_used < actor.attacks_per_turn) {
        tips[0] = "若能打到艾莉，让我先普攻。先用主动技能会触发她的免伤。";
      }
      return 0;
    }
    if (code === "excel_r045" && unit.hp > 0 && unit.hp === unit.max_hp) return 1;
    if (code === "excel_r120" && Number.isFinite(unit.mana)) {
      tips[0] = "完全躲开他的普攻，他就能再打。他还剩" + unit.mana + "魔，每追一格花一魔。";
      return 0;
    }
    if (code === "blood_eater" && unit.mana_points >= 8) return 0;
    if (code === "excel_r373" && unit.mana === 0) return 1;
    if (code === "excel_r363" && unit.mana_points >= 3) return 0;
    if (code === "excel_r382" && unit.mana < 0) return 0;
    if (code === "excel_r357" && unit.stats?.defense <= 2) return 1;
    return null;
  }
  if (code === "excel_r045" && unit.mana_points >= 2) {
    tips[1] = "已有" + unit.mana_points + "魔力点，巨大化消耗两点，先看哪边有空间。";
    return 1;
  }
  if (code === "excel_r188" && unit.mana === 1) return 2;
  if (code === "fire_funeral" && unit.stats?.attack === 1) return 2;
  if (code === "masamune" && unit.mounted_on_unit_id) return 2;
  if (code === "n" && unit.mana_points >= 2) return 2;
  if (code === "excel_r373" && unit.mana === 0) return 1;
  if (code === "excel_r382" && unit.mana < 0) return 1;
  return null;
}

export function heroAdvice(unit, enemy, actor, round, speaker = actor) {
  const all = unit && Object.hasOwn(lines, unit.hero_code) && lines[unit.hero_code];
  if (!all || unit.is_clone || unit.is_army_soldier || unit.banished || unit.alive === false) return null;
  const tips = enemy ? all.slice(3) : all.slice(0, 3);
  const focused = focus(unit, enemy, actor, tips, speaker);
  const index = focused ?? (enemy ? 0 : (Math.max(1, round || 1) - 1) % tips.length);
  return {tips, index, enemy, focused:focused != null};
}
