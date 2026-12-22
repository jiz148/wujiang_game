// Pick a starting page only. Never change the catalog order, action previews or AI.
// 90+ immediate warnings, 70–89 concrete mechanics, 50–69 available actions.
// Lower priorities leave room for a useful teammate suggestion.
import { conditionSlot } from './condition-slots.js';
import { venomAdvice } from './venom.js';
import { body, distance, near, status, targets, traitBlock } from './team-geometry.js';
import { positionKey } from '../vfx.js';

const pick = (slot, priority) => ({slot, priority});
const visible = (u, actor) => u?.id && u.position && u.player_id != null && u.alive !== false
  && !u.destroyed && !u.banished && u.occupied_cells?.length !== 0
  && (u.player_id === actor.player_id || u.stealth_revealed || !status(u, '隐身'));

function ready(a, actor, actions) {
  if (!a?.available) return false;
  if (a.kind === 'attack') return !actor.cannot_attack
    && !(actions.attacks_left < (a.attack_use_cost ?? 1));
  if (a.kind === 'move') return actions.can_move !== false && !actor.cannot_move && !actor.cannot_normal_move;
  return !actor.cannot_use_skills && !(a.cooldown_remaining > 0)
    && !(a.max_uses_per_battle != null && a.uses_this_battle >= a.max_uses_per_battle + (a.additional_battle_uses ?? 0));
}

// Treat a name match as a weak signal. A passive response being greyed out
// during our turn says nothing about whether it will work during a chain.
function actionScore(a, ctx) {
  const {actor, actions, units} = ctx;
  if (!ready(a, actor, actions)) return -1;
  const p = a.preview;
  if (!p) return 0;
  const enemy = units.some(u => u.player_id !== actor.player_id && targets(a, u));
  if (a.kind === 'attack') return enemy ? 50 : 0;
  if (a.target_mode === 'enemy') return enemy ? 63 : -1;
  if (!p.requires_target || a.target_mode === 'self') return 54;
  if (a.target_mode === 'unit' || a.target_mode === 'ally') {
    return units.some(u => targets(a, u)) ? 58 : -1;
  }
  if (p.selection?.mode === 'option') return p.selection.options?.length ? 54 : -1;
  // A cell preview is a union. It cannot prove multiple hits or safe aim.
  if (p.cells?.length) return enemy ? 58 : 51;
  return 0;
}

function byAction(ctx, {tips, index}) {
  const candidates = ctx.actions.actions.filter(a => a.kind === 'skill' && a.name?.length >= 2
    && a.timing !== 'passive' && !a.passive && tips.some(t => t.includes(a.name)));
  const scores = candidates.map(a => ({name:a.name, score:actionScore(a, ctx)}));
  const attack = ctx.actions.actions.find(a => a.code === 'attack');
  if (attack) scores.push({name:'普攻', score:actionScore(attack, ctx)});
  const grades = tips.map(text => {
    const matched = scores.filter(s => text.includes(s.name));
    // Do not promote a combo when only one part can be used.
    return matched.some(s => s.score < 0) ? -1 : Math.max(0, ...matched.map(s => s.score));
  });
  const best = Math.max(...grades);
  return pick(grades[index] === best ? index : grades.indexOf(best), Math.max(0, best));
}

function flameSlot({actor, subject, enemy, units}, usable) {
  const giants = units.filter(u => u.player_id === subject.player_id && u.hero_code === 'flame_giant_r062');
  const besideGiant = u => giants.some(g => body(g).some(p => body(u).some(q => distance(p, q) === 1)));
  if (enemy) return besideGiant(actor) ? pick(1, 86) : null;
  if (usable('passion_impact') && units.some(u => u.player_id !== actor.player_id && besideGiant(u))) return pick(1, 86);
  const summon = usable('summon_flame_giant');
  if (summon?.mana_cost === 0 && summon.preview?.cells?.length) return pick(2, 78);
  const patterns = usable('explosion')?.preview?.selection?.patterns;
  if (patterns?.length) {
    const occupied = new Set(units.flatMap(body).map(positionKey));
    if (patterns.some(cells => cells.length === 9 && cells.every(p => !occupied.has(positionKey(p))))) return pick(0, 72);
  }
  // Mentions of the summon in the other two lines aren't a cast recommendation.
  return pick(2, 30);
}

function tacticalSlot(ctx) {
  const {actor, subject:u, actions, enemy, units} = ctx;
  const usable = code => actions.actions.find(a => a.code === code && ready(a, actor, actions));
  const foes = units.filter(other => other.player_id !== u.player_id);
  const canTarget = code => {
    const a = usable(code);
    return a && foes.some(other => targets(a, other));
  };
  switch (u.hero_code) {
    case 'excel_r033':
      if (enemy) return u.mana === 0 ? pick(2, 78) : null;
      if (canTarget('lao_mage_hand')) return pick(0, 77);
      if (usable('lao_wave_bullet') && u.mana <= 1) return pick(1, 74);
      break;
    case 'excel_r045':
      if (!enemy && u.mana_points >= 2 && actions.actions.some(a => a.code === 'rock_grow')
          && !usable('rock_grow')?.preview?.selection?.options?.length) {
        return {...pick(1, 80), text:'已有' + u.mana_points + '魔力点，暂时不能巨大化。先检查周围的空位和技能限制。'};
      }
      break;
    case 'excel_r062':
      return flameSlot(ctx, usable);
    case 'excel_r079':
      if (enemy) break;
      if (canTarget('shiki_heart_eye_seal') && foes.some(other => targets(usable('attack'), other)
          && targets(usable('shiki_heart_eye_seal'), other)
          && other.skills?.some(s => ['protection','evasion'].includes(s.code)))) return pick(0, 81);
      if (canTarget('shiki_death_eye')) return pick(1, 75);
      break;
    case 'excel_r120': {
      if (enemy) return foes.filter(other => near(u, other, 1)).length >= 2 ? pick(2, 85) : null;
      const attack = usable('attack');
      const count = foes.filter(other => targets(attack, other)).length;
      if (count >= 2) return pick(2, 85);
      if (count) return pick(0, 72);
      if (u.mana >= 1 && usable('move')?.preview?.cells?.length) return pick(1, 73);
      break;
    }
    case 'fire_funeral':
      if (enemy && u.stats?.attack === 1) return pick(1, 81);
      if (enemy && near(actor, u, 1)) return pick(2, 75);
      break;
    case 'element_hunter':
      if (enemy) break;
      if (usable('water_wave') && (canTarget('blizzard') || canTarget('complete_burn'))) return pick(1, 76);
      if (canTarget('blizzard') && canTarget('complete_burn')) return pick(0, 75);
      if (!actions.attacks_left && usable('earth_walker')?.preview?.cells?.length) return pick(2, 74);
      break;
    case 'n':
      if (enemy && u.mana_points >= 2) return pick(2, 79);
      if (!enemy && u.mana === 1) return pick(1, 84);
      break;
    case 'blood_eater':
      if (!enemy && u.mana_points >= 8) return pick(0, 80);
      break;
    case 'masamune':
      if (enemy && u.mounted_on_unit_id) return pick(2, 79);
      if (!enemy && !u.mounted_on_unit_id && actions.attacks_left >= 3) return pick(1, 77);
      break;
  }
  return null;
}

export function recommendedTip(actor, subject, battle, actions, speech) {
  const fallback = pick(speech?.index ?? 0, speech?.focused ? 76 : 0);
  if (!speech || !actions?.actions || battle.winner || battle.pending_chain || battle.pending_respawn
      || battle.pending_damage_choice || !visible(actor, actor)) return fallback;
  const active = battle.control_handoff_unit_id || battle.active_turn_unit_id;
  if (active && active !== actor.id) return fallback;
  const block = subject.traits?.length && traitBlock(subject, battle.field_effects);
  if (block) {
    const who = speech.enemy ? '对方' : '我';
    return {...pick(0, 90), tone:'danger', caption:'特性失效', cells:body(subject),
      text:(block === '刀锋无效化' ? '紧挨刀锋剑士，' : '受「' + block + '」影响，') + who + '的特性暂时不生效。'};
  }
  const units = battle.units.filter(u => visible(u, actor));
  const ctx = {actor, subject, battle, actions, enemy:speech.enemy, units};
  const venom = venomAdvice(ctx);
  if (venom) return venom;
  // The action bundle belongs only to the acting unit. An inspected teammate
  // keeps their own notes unless there is a concrete joint play.
  if (!speech.enemy && subject.id !== actor.id) return fallback;
  const special = conditionSlot(ctx) ?? tacticalSlot(ctx);
  if (special && special.priority >= fallback.priority) return special;
  return speech.focused || speech.enemy ? fallback : byAction(ctx, speech);
}
