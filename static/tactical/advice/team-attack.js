import { aligned, body, distance, status, targets, trait } from './team-geometry.js';
import { positionKey } from '../vfx.js';

// A target list alone doesn't say whether allies take damage. Only consider
// skills whose resolution damages both sides, and only server-supplied shapes.
const bothSides = new Set(['pierce', 'shield_lob', 'shield_sweep', 'shield_volley',
  'machine_gun', 'large_machine_gun', 'large_dragon_breath', 'satellite_cannon',
  'breath_cannon', 'electronic_laser', 'sacrifice_sword']);

function areaAlternatives({actor, units, available}) {
  const choices = available.filter(a => bothSides.has(a.code)
    && a.preview?.selection?.mode === 'pattern_cells' && a.preview.selection.patterns?.length);
  const suggestions = new Map();
  if (!choices.length) return suggestions;
  const friends = new Map();
  const enemies = new Map();
  for (const unit of units) {
    if (unit.player_id == null || !unit.occupied_cells?.length) continue;
    const side = unit.player_id === actor.player_id ? friends : enemies;
    for (const cell of body(unit)) side.set(positionKey(cell), unit);
  }
  // A single pass per action for the whole team. A safer area must cover
  // the same enemy and avoid *every* friendly footprint, including summons.
  for (const action of choices) {
    const risky = new Map();
    const clear = new Map();
    for (const shape of action.preview.selection.patterns) {
      const keys = shape.map(positionKey);
      const foe = keys.map(key => enemies.get(key)).find(Boolean);
      if (!foe || foe.cannot_be_targeted || foe.mounted_on_unit_id) continue;
      const friend = keys.map(key => friends.get(key)).find(Boolean);
      if (!friend) {
        if (!clear.has(foe)) clear.set(foe, shape);
      } else if (friend !== actor) {
        if (!risky.has(foe)) risky.set(foe, new Set());
        risky.get(foe).add(friend);
      }
    }
    for (const [foe, partners] of risky) {
      if (!clear.has(foe)) continue;
      for (const friend of partners) {
        if (suggestions.has(friend.id) || friend.mounted_on_unit_id || trait(friend, '己方伤害免疫')
            || trait(friend, '水银免友伤')) continue;
        suggestions.set(friend.id, {priority:63, tone:'attack', caption:'避开友军', cells:clear.get(foe),
          text:`${action.name}也会波及队友。打${foe.name}时，选这片范围能避开${friend.name}。`});
      }
    }
  }
  return suggestions;
}

const followUps = {
  shield_flat_shot:'命中后可降守1，持续四轮',
  robin_cursed_armor:'能降守1，持续三轮',
  paralyzing_glove:'可限制普通移动三轮',
  shiki_death_eye:'可封住移动、攻击和主动技能两轮',
};

function followUp({actor, ally, units, battle, available}, shot) {
  if (battle.next_turn_unit_id !== ally.id || ally.cannot_attack || ally.mounted_on_unit_id
      || (ally.siege_reload_cycle && !ally.siege_loaded) || !(ally.stats?.attack_range > 0)) return null;
  const casts = available.filter(a => Object.hasOwn(followUps, a.code));
  for (const enemy of units) {
    if (enemy.player_id == null || enemy.player_id === actor.player_id || enemy.physical_immunity
        || enemy.cannot_be_targeted || enemy.mounted_on_unit_id || enemy.standable_terrain
        || !body(ally).some(p => body(enemy).some(q => aligned(p, q)
          && distance(p, q) > 0 && distance(p, q) <= ally.stats.attack_range))) continue;
    const cast = casts.find(a => targets(a, enemy)
      && !(a.code === 'shield_flat_shot' && status(enemy, '平射降守')));
    if (cast && !trait(enemy, '亚历山大技能效果免疫') && !trait(enemy, '世界之种技能效果免疫')
        && !trait(enemy, '北境技能效果免疫') && !status(enemy, '终结')) {
      return {priority:76, tone:'attack', caption:'先手配合', cells:body(enemy),
        text:`${ally.name}下一位行动，${enemy.name}在其基础射程内。先用${cast.name}，${followUps[cast.code]}。`};
    }
    if (!shot?.preview?.attack_guide || !targets(shot, enemy)
        || (actor.performed_active_skill && trait(enemy, '技能后免伤'))) continue;
    if (enemy.total_shields > 0 && !shot.attack_payload?.ignore_shield) {
      return {priority:70, tone:'attack', caption:'先耗盾', cells:body(enemy),
        text:`${enemy.name}有${enemy.total_shields}层盾，也在${ally.name}的基础射程内。我可先普攻耗盾，方便队友接手。`};
    }
    if (enemy.hp < enemy.max_hp) return {priority:42, tone:'attack', caption:'共同目标', cells:body(enemy),
      text:`${enemy.name}只剩${enemy.hp}血。下一位是${ally.name}，位置不变就能考虑集火。`};
  }
  return null;
}

export function attackAdvice(ctx) {
  const {actor, ally, available, special, shared} = ctx;
  if (special('刚正面')) return null;
  const shot = available.find(a => a.kind === 'attack' && a.code === 'attack');
  const sweep = trait(actor, '攻击周围5×5') || (actor.hero_code === 'excel_r351' && trait(actor, '攻击一周'));
  if (sweep && shot && targets(shot, ally) && !ally.physical_immunity
      && !trait(ally, '己方伤害免疫') && !trait(ally, '水银免友伤')) {
    return {priority:94, tone:'danger', caption:'普攻波及', cells:body(ally),
      text:`我的普攻也会打到${ally.name}。先调整站位，让队友离开攻击范围。`};
  }
  const combo = followUp(ctx, shot);
  if (combo?.priority > 63) return combo;
  shared.areas ??= areaAlternatives(ctx);
  return shared.areas.get(ally.id) ?? combo;
}
