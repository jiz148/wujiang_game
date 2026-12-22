// Hooks here are hero-specific effects, not team composition bonuses.
import { body, closestStops, distance, near, status, targets, trait } from './team-geometry.js';

const cue = (priority, tone, caption, cells, text) => ({priority, tone, caption, cells, text});
const skillMove = new Set(['mana_pull', 'shiki_heart_eye_move', 'exchange', 'bird_soul',
  'bird_soul_free', 'ogre_call', 'rainbow_mirror', 'wing_gust']);
const moved = [
  ['受助振翅', '攻守速各加1', '受助振翅'],
  ['受助甲片', '攻守各加2', '盾虫受助振翅'],
  ['安德鲁协同', '守和魔能力值各加1'],
  ['塞克托鲁协同布阵', '攻和魔能力值各加1，还能重置剑斗之魂'],
  ['斯巴达克斯协同', '双攻并重置大招'],
];

function helpMove({ally, available}) {
  const move = available.find(a => skillMove.has(a.code) && targets(a, ally));
  if (!move) return null;
  if (trait(ally, '亚历山大协同')) {
    return cue(84, 'danger', '协同条件', body(ally),
      `${move.name}属于技能。亚历山大要靠友方非技能效果位移，才能重置战斗飓风。`);
  }
  if (ally.cannot_move || ally.cannot_be_targeted || status(ally, '心眼封锁') || status(ally, '终结')) return null;
  let effect;
  if (trait(ally, '剑斗兽协同')) {
    if (ally.hero_code === 'excel_r195') effect = '魔能力值加1，本轮可移动两次';
    if (ally.hero_code === 'excel_r191' && !status(ally, '剑斗协同增益')) effect = '攻和魔能力值各加1';
  } else {
    const gain = moved.find(([name, , buff]) => trait(ally, name) && (!buff || !status(ally, buff)));
    effect = gain?.[1];
  }
  if (!effect) return null;
  const text = move.code === 'wing_gust'
    ? `${move.name}若能推走${ally.name}，就能让它${effect}。`
    : `用${move.name}让${ally.name}实际换格，就能让它${effect}。`;
  return cue(81, 'support', '友方位移', body(ally), text);
}

function separation({actor, ally, units, stops, special}) {
  for (const source of [actor, ally]) {
    const partner = source === actor ? ally : actor;
    const flame = trait(source, '炎人周围灼烧');
    const hot = trait(source, '金角炽热');
    if ((flame || hot) && !special('刚正面') && near(source, partner, 1) && !near(source, partner, 0)
        && !trait(partner, '己方伤害免疫') && !trait(partner, '水银免友伤')) {
      const when = flame ? '每个武将回合末按攻4' : '自己回合开始时按攻3';
      const cells = closestStops(stops, p => body(ally).every(q => distance(p, q) > 1));
      return cue(flame ? 95 : 90, cells.length ? 'move' : 'danger',
        cells.length ? '拉开距离' : '相邻误伤', cells.length ? cells : body(ally),
        `${source.name}${when}波及相邻友军。和${ally.name}隔开一格更安全。`);
    }
    if (!trait(source, '孤军前锋') || !near(actor, ally, 3)) continue;
    const others = units.filter(u => u !== actor && u !== ally && u.occupied_cells?.length !== 0);
    const enemies = others.filter(u => u.player_id != null && u.player_id !== actor.player_id);
    if (!enemies.some(u => near(u, source, 3))) continue;
    const cells = closestStops(stops, p => {
      const here = {position:p};
      if (near(here, ally, 3)) return false;
      const front = source === actor ? here : ally;
      return enemies.some(u => near(u, front, 3))
        && !others.some(u => u.player_id === actor.player_id && near(u, front, 3));
    });
    if (cells.length) return cue(64, 'move', '拉开加攻守', cells,
      `与${ally.name}拉开距离。${source.name}周围7×7内有敌无友时，攻守各加1。`);
  }
  return null;
}

function passiveCover({actor, ally, actions, special}) {
  if (special('真男人模式') || actor.cannot_use_skills || status(actor, '心眼封锁')) return null;
  for (const skill of actions.actions) {
    if (skill.timing !== 'passive' || skill.cooldown_remaining > 0 || actor.mana < skill.mana_cost
        || (skill.max_uses_per_turn != null && skill.uses_this_turn >= skill.max_uses_per_turn)
        || (skill.max_uses_per_battle != null && skill.uses_this_battle >= skill.max_uses_per_battle)) continue;
    let effect;
    if (skill.code === 'hope_strange_shield' && actor.mana_points >= 1 && targets(skill, ally)) {
      effect = '留1魔力点，奇异盾能给周围5×5内同时受影响的友军各加一层临时盾。';
    }
    if (skill.code === 'gladiator_roar' && near(actor, ally, 5)) {
      effect = '敌方回合可用咆哮，把11×11内针对队友的单体行动引向我。每个敌方回合一次。';
    }
    if (skill.code === 'mercury_defense' && near(actor, ally, 4) && !ally.cannot_move && !actor.cannot_move) {
      effect = '防御水银能让队友移一格，我再补到原位。原来的攻击或技能仍会结算。';
    }
    if (skill.code === 'haunting' && targets(skill, ally)) {
      effect = '作祟能取消敌方主动技能对一名队友的效果。多人同时中招时要选一个。';
    }
    if (effect) return cue(55, 'support', skill.name, body(ally), `${ally.name}在保护范围内。${effect}`);
  }
  return null;
}

export function positionAdvice(ctx) {
  const {actor, ally, available, stops} = ctx;
  if (actor.mounted_on_unit_id || ally.mounted_on_unit_id) return null;
  const space = separation(ctx);
  if (space?.priority >= 90) return space;
  if (trait(ally, '友技暂存')) {
    const cast = available.find(a => a.kind === 'skill' && a.timing === 'active' && targets(a, ally));
    if (cast) return cue(92, 'danger', '技能会被暂存', body(ally),
      `${ally.name}会暂存我用的${cast.name}，自己不受其效果。再用别的主动技能会替换暂存。`);
  }
  const move = helpMove(ctx);
  if (move) return move;
  if (!ally.cannot_be_targeted && !trait(ally, '亚历山大技能效果免疫')) {
    const wall = available.find(a => a.code === 'shield_wall' && targets(a, ally));
    if (wall && !status(actor, '盾墙') && !status(ally, '盾墙')) {
      return cue(83, 'support', '双人盾墙', body(ally),
        `和${ally.name}组成盾墙，双方按守${actor.hero_code === 'excel_r256' ? 5 : 4}并共享格挡。分开就会解除。`);
    }
    if (!status(ally, '举盾') && available.some(a => a.code === 'shield_raise' && targets(a, ally))) {
      return cue(71, 'support', '举盾', body(ally),
        `现在举盾能护住${ally.name}。一轮内近身伤害减1，其他伤害减2，同名不叠加。`);
    }
  }
  if (space) return space;
  for (const source of [actor, ally]) {
    const friend = source === actor ? ally : actor;
    if (trait(source, '亚历山大魔免光环')) {
      if (near(source, friend, 2)) return cue(46, 'support', '魔免光环', body(ally),
        `和${ally.name}保持在两格内。亚历山大的魔免光环能保护身边的队友。`);
      const cells = !friend.magic_immunity && closestStops(stops, p => near({position:p}, ally, 2));
      if (cells?.length) return cue(56, 'move', '进入光环', cells,
        source === actor ? `我靠近${ally.name}，两格内就能用魔免光环保护队友。`
          : '走到亚历山大身体两格内，我就能获得魔免光环的保护。');
    }
    if (trait(source, '巨盾相邻减伤') && friend.name.includes('巨盾') && near(actor, ally, 1)) {
      return cue(44, 'support', '巨盾相邻', body(ally),
        `与${ally.name}相邻时，${source.name}已有的每项数值减伤都能再多减1。`);
    }
    if (trait(source, '六武冢协同') && /六武冢|紫炎/.test(friend.name) && near(actor, ally, 5)) {
      return cue(43, 'support', '可替队友挡伤', body(ally),
        `保持在五格内，${source.name}的范加1，还可替${friend.name}承受致命伤。`);
    }
  }
  return passiveCover(ctx);
}
