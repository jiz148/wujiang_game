// Slots refer to the three existing lines on the corresponding side of the catalog.
import { body, distance, near, status, targets, trait } from './team-geometry.js';

const pick = (slot, priority) => ({slot, priority});
const covers = (cells, unit) => cells?.some(p => body(unit).some(q => p.x === q.x && p.y === q.y));
const trueHero = u => !u.is_clone && !u.is_summon && !u.is_army_soldier;
const bambooMarks = {excel_r334:'火之竹光', excel_r335:'冰之竹光', excel_r336:'岩之竹光'};

function sanctuary(fields, unit) {
  return fields.some(f => f.active !== false && ['天空的圣域', '天空圣域'].includes(f.weather_name || f.name)
    && (f.cells?.length === 0 || covers(f.cells, unit)));
}

// Test a single legal footprint, not the union of the skill's preview cells.
// Count each body once and include the caster among possible friendly hits.
function cleanBreath(action, actor, units) {
  const patterns = action?.preview?.selection?.patterns;
  if (!patterns?.length) return false;
  const friends = units.filter(u => u.player_id === actor.player_id);
  const foes = units.filter(u => u.player_id !== actor.player_id && targets(action, u) && !u.magic_immunity);
  return foes.length >= 2 && patterns.some(cells => cells.length === 4
    && foes.filter(u => covers(cells, u)).length >= 2 && !friends.some(u => covers(cells, u)));
}

export function conditionSlot({actor, subject: u, battle, actions, enemy, units}) {
  if (!u || u.is_clone || u.is_summon || u.is_army_soldier) return null;
  const fields = battle?.field_effects ?? [];
  const hasTrait = name => trait(u, name, fields);
  const ready = code => actions?.actions?.find(a => a.code === code && a.available
    && !(a.kind === 'skill' && actor.cannot_use_skills)
    && !(a.kind === 'attack' && (actor.cannot_attack || actions.attacks_left === 0)));
  const foe = other => other.player_id !== u.player_id;
  const ally = other => !foe(other) && other.id !== u.id;
  const canHit = (code, matches) => {
    const action = ready(code);
    return action && units.some(other => foe(other) && targets(action, other) && matches(other));
  };

  switch (u.hero_code) {
    case 'excel_r137':
      if (enemy) {
        if (u.hp < u.max_hp / 2 && !u.cannot_heal) return pick(1, 83);
        if (u.hp >= u.max_hp / 2 && hasTrait('不死保留')) return pick(0, 81);
      } else if (u.hp < u.max_hp && !u.cannot_heal && canHit('undead_boy_devour', target => target.hp > 0)) {
        return u.hp === u.max_hp / 4 && hasTrait('不死保留') ? pick(2, 89) : pick(1, 82);
      }
      break;
    case 'excel_r138':
      if (enemy) return u.mana_points >= 2 ? pick(0, 81) : null;
      if (u.mana === 0 && u.mana_points >= 2 && ready('messenger_reincarnation')) return pick(0, 88);
      if (u.mana_points === 1 && ready('messenger_creation')) return pick(1, 79);
      break;
    case 'excel_r152': {
      const marked = target => status(target, '精神压制');
      if (enemy) {
        if (units.some(other => foe(other) && marked(other))) return pick(1, 86);
        if (status(u, '超感知') && u.mana >= 1) return pick(2, 80);
      } else if (canHit('mental_burst', marked)
          && !units.some(other => !foe(other) && marked(other))) return pick(1, 87);
      break;
    }
    case 'excel_r181':
      if (hasTrait('伊郎破盾')) {
        const pierces = target => target.total_shields > 0 && target.stats?.defense < u.stats?.attack;
        if (enemy ? actor && pierces(actor) : canHit('attack', pierces)) return pick(0, 84);
      }
      break;
    case 'excel_r188':
      if (enemy) return u.race === '天使' && sanctuary(fields, u) ? pick(0, 81) : null;
      if (cleanBreath(ready('remote_dragon_breath'), u, units)) return pick(1, 82);
      break;
    case 'excel_r238':
    case 'excel_r239':
    case 'excel_r240':
      if (u.mana === 0 && (enemy || ready('hell_pressure_free') || ready('hell_orb_free')
          || ready('hell_spear_free') || ready('hell_wall_free'))) return pick(2, 79);
      break;
    case 'excel_r257':
      if (enemy) return status(u, '巨盾拔刀') ? pick(2, 82) : null;
      if (ready('shield_draw_blade') && units.some(other => foe(other) && near(u, other, 1))) return pick(2, 80);
      break;
    case 'excel_r269':
      if (enemy) {
        if (actor && hasTrait('刀锋无效化') && near(u, actor, 1)) return pick(0, 81);
      } else {
        if (hasTrait('刀锋无效化') && units.some(other => ally(other) && near(u, other, 1)
            && other.traits?.length)) return pick(1, 84);
        if (hasTrait('独行剑士') && !units.some(other => ally(other) && trueHero(other))) return pick(2, 72);
      }
      break;
    case 'excel_r289':
      if (u.hp < u.max_hp && (enemy ? actor?.hp > u.hp
          : canHit('meteor_equal_pain', other => other.hp > u.hp))) return pick(0, 84);
      break;
    case 'excel_r292':
      if (hasTrait('圣域机动') && sanctuary(fields, u)) return pick(enemy ? 1 : 2, 81);
      break;
    case 'excel_r303':
      if (u.hp < u.max_hp / 2 && hasTrait('昼行追猎')) return pick(enemy ? 1 : 2, 86);
      break;
    case 'excel_r327':
      if (!enemy && hasTrait('普攻破魔') && hasTrait('普攻无法被回避')
          && canHit('attack', target => target.total_shields > 0 || target.dodge_charges > 0)) return pick(2, 81);
      break;
    case 'excel_r334':
    case 'excel_r335':
    case 'excel_r336':
      if (enemy) {
        if (actor && status(actor, bambooMarks[u.hero_code])) return pick(0, 89);
        if (u.hero_code !== 'excel_r336' && u.hp === u.max_hp && hasTrait('地缝竹满血续命')) return pick(2, 76);
      } else if (u.hp === 0.25 && hasTrait('地缝竹满血续命')) {
        const light = ready('soul_bamboo_light');
        if (units.some(other => ally(other) && targets(light, other) && other.hp < other.max_hp
            && !other.cannot_heal)) return pick(u.hero_code === 'excel_r334' ? 1 : 2, 88);
      }
      break;
    case 'excel_r351': {
      // Death blast is centred on the anchor, not every cell of the 2×2 body.
      const exposed = other => other.id !== u.id && other.player_id === actor?.player_id
        && body(other).some(p => distance(p, u.position) <= 5);
      if (hasTrait('热源死爆') && (enemy || ready('beast_self_destruct'))
          && units.some(exposed)) return pick(enemy ? 0 : 2, 85);
      if (!enemy && targets(ready('heat_conduction'), u)
          && ((!u.cannot_heal && u.hp < u.max_hp) || u.mana < u.max_mana)) return pick(1, 77);
      break;
    }
    case 'excel_r357':
      if (!enemy && u.stats?.defense <= 2 && hasTrait('守1破坏')) return pick(0, 88);
      break;
  }
  return null;
}
