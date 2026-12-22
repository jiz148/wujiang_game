// Read only the public field footprint and the actor's current action previews.
import { body, closestStops, distance, near as within, status, targets, trait as activeTrait } from './team-geometry.js';

const label = u => u.hero_code === 'excel_r275' ? '海龙' : u.hero_code === 'excel_r176' ? '海皇' : u.name.split('。').pop();
const same = (p, q) => p.x === q.x && p.y === q.y;
const contains = (cells, p) => cells?.some(q => same(p, q));
const touches = (cells, unit) => body(unit).some(p => contains(cells, p));
const surrounds = (cells, unit) => body(unit).every(p => contains(cells, p));
const near = (u, p, n) => body(u).some(q => distance(p, q) <= n);
const patterns = a => a.preview?.selection?.mode === 'pattern_cells' ? a.preview.selection.patterns || [] : [];
const skill = (u, code) => u.skills?.find(s => s.code === code);
const immune = u => status(u, '终结') || status(u, '代行契约附着');
const fire = u => u.attribute === '火' || u.attribute === '炎';
const hint = (priority, caption, text, cells, tone = priority >= 90 ? 'danger' : 'support') =>
  ({priority, caption, text, cells, tone});

const blade = (fields, u) => u.hero_code !== 'excel_r269'
  && fields.some(f => f.name === '刀锋无效化' && touches(f.cells, u));
const hasTrait = (fields, u, name) => activeTrait(u, name) && !blade(fields, u);
const avoidsFriendlyDamage = (ctx, fields, u) => ctx.special?.('刚正面') || hasTrait(fields, u, '己方伤害免疫')
  || hasTrait(fields, u, '水银免友伤') || status(u, '代行契约附着');

// A local aura can be temporarily empty. Only a global weather object has
// an empty footprint AND one of these public names. Sanctuary has two names.
const weatherName = f => f.weather_name === '天空的圣域' ? '天空圣域' : f.weather_name;
const globalNames = new Set(['大海', '暴雨', '烈日', '寒霜', '大雪崩', '天空的圣域', '万魔殿',
  '湿地草原', '沙尘', '剧毒沼泽', '毒蛇沼泽', '电磁场', '王者的看破', '无常之雾', '浮鹤城', '白兵战', '天神的狂沙']);
function covers(field, u) {
  if (field.cells?.length) return touches(field.cells, u);
  return field.cells?.length === 0 && (globalNames.has(field.name)
    || (field.name === '天空圣域' && field.weather_owner_player_id != null));
}

const casts = {
  water_home:'大海', atlantis:'大海', deep_sea_jewel:'大海', azure_gem:'暴雨', sky_fire:'烈日',
  sun_wheel_summon:'烈日', sky_sanctuary:'天空圣域', pandemonium:'万魔殿', wetland_grassland:'湿地草原',
  frost_weather:'寒霜', small_frost:'寒霜', big_avalanche:'大雪崩', poison_marsh:'剧毒沼泽',
  python_poison_spread:'剧毒沼泽', electromagnetic_field:'电磁场', wuchang_mist:'无常之雾',
  kings_insight:'王者的看破', floating_crane_city:'浮鹤城', wind_sand:'沙尘', sky_sandstorm:'天神的狂沙',
};

function seaBonus(u, trait, current, noRecovery) {
  if (trait('大海恩典') && current.size === 0) return '仅受大海覆盖时，每轮有一次额外免费施技机会';
  if (trait('海中骑士')) return '的特性会额外加2速，复制冷却结束后可在海中再用';
  if (trait('海中恢复')) return noRecovery || u.cannot_heal ? '守加1' : '守加1，自己回合开始时还能自然回血';
  if (trait('海中三倍速')) return '速变为三倍，穿过友军也可能造成伤害';
  if (trait('渔人连击')) return '飞跃和回避免去原本的魔费，击破敌人能再加普攻次数';
  if (trait('海中自然回复') && !noRecovery && !u.cannot_heal) return '在自己回合开始时能自然回血回魔';
  if (skill(u, 'orca_water_fish')) return '召唤水炮鱼时一次可召两只';
  return '速、普攻和伤害技能威力各加1';
}

// Effects here refer to an individual weather's contribution, never the sum
// of all modifiers or a predicted amount of life lost.
function weatherChange(name, u, fields, current, noRecovery) {
  const trait = t => hasTrait(fields, u, t);
  const monkey = trait('随天之利');
  const gain = text => ({text, priority:77});
  const loss = (text, priority = 91) => ({text, priority});
  if (current.has(name) || immune(u)) return null;
  if (trait('大海恩典') && current.size === 1 && current.has('大海')) {
    return loss('会失去仅有大海时的额外免费施技机会', 94);
  }
  switch (name) {
    case '大海':
      if (u.attribute === '水' || monkey) return gain(seaBonus(u, trait, current, noRecovery));
      if (u.skills?.some(s => ['dragon_breath', 'remote_dragon_breath', 'pierce', 'missile',
          'remote_pierce', 'machine_gun', 'large_pierce', 'blaze_breath'].includes(s.code))) {
        return loss('原威力至少为1的伤害技能会减1威力');
      }
      break;
    case '暴雨':
      if (trait('渔人连击') && !current.has('大海')) return gain('击破敌方单位能永久增加每轮普攻次数');
      if (u.attribute === '水' || monkey) return gain('速、普攻和伤害技能威力各加1');
      if (fire(u)) return loss('速加1，但普攻威力减1');
      break;
    case '烈日':
      if (u.attribute === '水') return loss('普攻和伤害技能威力各减1');
      if (fire(u) || monkey) return gain('普攻和伤害技能威力各加1' + (monkey ? '' : '，速至少为2时还会减速'));
      break;
    case '万魔殿':
      if (u.race === '恶魔' || monkey) return gain('攻加1，每次普攻后有一半机会再加一次普攻');
      break;
    case '天空圣域':
      if (skill(u, 'vitality_blast')) return gain('满足元气爆破的天气条件，结算时也要留在圣域');
      if (trait('圣域机动')) return gain('普通移动次数加1，位移后重置本轮技能使用次数');
      if (u.race === '天使' || trait('天使兼属') || monkey) return gain('魔上限加1，免疫攻击和技能中的破魔、半破魔段');
      break;
    case '湿地草原':
      if (u.level === 1 || monkey) return gain('普攻和反击都能破魔，技能不变');
      break;
    case '大雪崩':
      if (u.attribute === '冰' || monkey) return gain('速加2，不受大雪崩的移动和施技限制');
      return loss('也不能移动或使用主动技能，普攻不受这场雪限制', 96);
    case '寒霜':
      if (trait('寒霜体质')) return gain('免受非伤害技能影响，每段伤害有一半机会无效');
      if (trait('寒霜龙体')) return gain('速加1，每段伤害有三分之一机会无效');
      if (u.attribute !== '冰' && !monkey) return loss('速减1，施技时通常要多付1魔');
      break;
    case '沙尘':
      if (monkey) break;
      if (status(u, '隐身')) return loss('会立即现身，沙尘里也不能再隐身', 96);
      if (trait('沙尘自然回复') && !noRecovery && !u.cannot_heal) return gain('在沙尘中且未隐身，自己回合开始时可自然回复');
      if (skill(u, 'evasion')) return loss('的回避距离减1，普通的一格回避会失效');
      if (u.attribute !== '土' && !u.mounted_on_unit_id) return loss('在自己回合结束时也会受到沙尘伤害');
      break;
    case '剧毒沼泽':
      if (u.name.includes('毒蛇')) return gain(noRecovery ? '速加1' : '速加1，自己回合开始时按剧毒计数点回魔');
      if (status(u, '毒蛇计数点')) return loss('每有1个毒蛇计数点就会减1速');
      break;
    case '电磁场':
      if (!monkey && !u.mounted_on_unit_id && u.skills?.some(s => s.mana_cost > 0)) {
        return loss('每次实际付魔都要损失最大生命的1/8，零费不触发', u.hp <= u.max_hp / 8 ? 98 : 92);
      }
      break;
    case '无常之雾':
      if (!monkey && u.hero_code !== 'excel_r027' && !status(u, '侯鸟标记')) {
        return loss('普攻和主动技能都有一半机会失败，失败照常消耗', 94);
      }
      break;
    case '浮鹤城':
      if (!monkey && !u.name.startsWith('冰帝。浮鹤')) return loss('范减3至最低1，主动技能还有一半机会失败');
      break;
    case '王者的看破':
      if (!monkey && !u.mounted_on_unit_id && u.hero_code !== 'excel_r028' && !u.cannot_use_skills
          && u.skills?.some(s => ['passive', 'reaction'].includes(s.timing) && !s.cooldown_remaining
            && s.mana_cost <= u.mana)) return loss('本回合若声明被动或反应技能，也要承受3/4血的伤害', 96);
      break;
    case '天神的狂沙':
      if (u.skills?.length > 1) return loss('也只能用黄金柜宣告的技能，连锁技能同样受限', 94);
      break;
  }
  return null;
}

function upcomingWeather(a, ctx, fields, current, noRecovery) {
  const {actor, ally, team} = ctx;
  const name = casts[a.code];
  if (name === '王者的看破' && (ctx.special?.('真男人模式') || ctx.special?.('慢速模式')
      && ally.skills?.some(s => s.uses_this_turn > 0))) return null;
  const change = weatherChange(name, ally, fields, current, noRecovery);
  if (!change) return null;
  const risk = change.priority >= 90;
  let cells = body(ally);
  let title = a.name === name ? `开启${name}后` : `用${a.name}带来${name}后`;
  if (a.code === 'water_home' || a.code === 'azure_gem') {
    // A pattern is a complete legal cast. Do not mix cells from different choices.
    const choices = patterns(a).filter(p => touches(p, ally) && (name !== '大海' || p.length === 25));
    if (!choices.length) return null;
    const friendly = p => !team.some(u => u !== actor && u !== ally && touches(p, u)
      && (name === '大海' ? u.attribute !== '水' : fire(u) || hasTrait(fields, u, '大海恩典')));
    const pattern = choices.find(p => friendly(p) && touches(p, actor)) || choices.find(friendly);
    if (!risk && !pattern) return null;
    if (!risk) cells = pattern;
    title = name === '大海' ? '用家乡铺出大海' : '用碧蓝宝石降下暴雨';
  } else if (a.code === 'sun_wheel_summon') {
    if (a.preview?.placement_size !== 3) return null;
    cells = a.preview.cells.filter(p => near(ally, {x:p.x + 1, y:p.y + 1}, 7));
    if (!cells.length) return null;
    title = '日轮落在这些格会带来烈日';
  } else if (a.code === 'python_poison_spread' && !touches(a.preview?.cells, ally)) return null;
  else if (a.code === 'wind_sand') {
    if (!patterns(a).length || !a.preview.target_unit_ids?.length) return null;
    title = '风沙区内有单位就会起全场沙尘';
  }
  const cost = a.mana_cost > 0 ? `花${a.mana_cost}魔` : '';
  if (risk && ['azure_gem', 'water_home'].includes(a.code)) {
    return hint(change.priority, name, `${cost}${title}时避开${label(ally)}，否则${change.text}。`, cells);
  }
  return hint(change.priority, name, `${cost}${title}，${label(ally)}${change.text}。`, cells);
}

// Only call out optional hostile areas when a visible enemy is in the same
// selectable pattern. A preview's union of all cells cannot establish that.
const dangerousAreas = {
  hero_king_ea:'到我下次回合开始，还在区里的单位会永久消失',
  chainsaw_storm:'自己回合末留在风暴里会受威力5的伤害，无视魔免',
  chemical_gas:'毒气里会减速，自己回合末还有失血风险',
  thorn_cannon:'荆棘会减速，自己进攻轮开始还会受威力3的破魔场地伤',
  advanced_smoke_bomb:'烟里不能普攻或使用伤害技能',
  fire_vortex:'边界会变成地形，圈内非火属性单位回合末有受伤风险',
};

function fieldAction(a, ctx, fields) {
  const {actor, ally, units} = ctx;
  const who = label(ally);
  const cells = body(ally);
  const targeted = targets(a, ally);
  const trait = t => hasTrait(fields, ally, t);
  if (['grand_whirlpool', 'sand_king_gust', 'chainsaw_storm', 'chemical_gas', 'thorn_cannon', 'fire_vortex'].includes(a.code)
      && (avoidsFriendlyDamage(ctx, fields, ally) || ally.mounted_on_unit_id)) return null;
  if (targeted && a.mana_cost > 0 && a.target_mode === 'ally' && !a.preview?.selection && !a.variable_mana_cost
      && !a.extra_turn_uses_available && !ally.mounted_on_unit_id && !ally.cannot_be_targeted
      && fields.some(f => f.name === '四月一日双费' && f.source_unit_id === ally.id)) {
    return hint(93, '额外魔费', `对四月一日用${a.name}时，双费会把这次技能的魔费加倍。先核对余魔。`, cells);
  }
  switch (a.code) {
    case 'air_ring': {
      if (!trait('飞行') || fields.some(f => f.name === '空气环' && surrounds(f.cells, ally))) break;
      const area = patterns(a).find(p => surrounds(p, ally));
      if (area) return hint(82, '空气环', `让${who}全身留在空气环里，飞行时速无限。敌方飞行单位也能借用。`, area);
      break;
    }
    case 'great_cold_wave': {
      if (actor.name !== '冰帝随从。里次元窃习者') break;
      const area = patterns(a).find(p => touches(p, ally) && units.some(u => u.player_id != null && u.player_id !== actor.player_id
        && touches(p, u) && !u.magic_immunity && !units.some(v => v.player_id === u.player_id && v.name === actor.name)));
      if (area) return hint(72, '大寒波', `只要我还在场，大寒波就不会封住${who}的普攻和技能。敌方若有同名武将也能豁免。`, area);
      break;
    }
    case 'zanci_time_stop': {
      if (!ally.name.includes('六武冢')) break;
      const area = patterns(a).find(p => touches(p, ally));
      if (area) return hint(75, '时停加速', `把${who}罩进六武冢的时停，留在区内就能加3速。`, area);
      break;
    }
    case 'trench': {
      if (!ally.name.includes('钢铁')) break;
      const area = patterns(a).find(p => touches(p, ally));
      if (area) return hint(79, '壕沟防护', `${who}留在壕沟里有三分之一机会挡住伤害，挡住后还能回1魔。`, area);
      break;
    }
    case 'rock_absorb':
      if (targeted && !ally.magic_immunity && !immune(ally) && touches(a.preview.secondary_cells, ally)
          && !trait('友技暂存') && !trait('亚历山大技能效果免疫')
          && !(trait('寒霜体质') && fields.some(f => weatherName(f) === '寒霜'))) {
        return hint(94, '岩吸波及', `${who}也在岩吸范围内。没被护盾挡住时，所选能力会减1。`, cells);
      }
      break;
    case 'grand_whirlpool':
      if (targeted && within(actor, ally, 2) && !ally.magic_immunity) {
        return hint(93, '漩涡误伤', `大漩涡拉人后，${who}若与我相邻，也会被卷进伤害范围。`, cells);
      }
      break;
    case 'quake_fissure':
      if (targeted && touches(a.preview.cells, ally) && !ally.magic_immunity && !immune(ally)) {
        return hint(97, '裂变波及', `此处开大地的裂变也会封住${who}的主动技能，区内实际失血还会翻倍。`, cells);
      }
      break;
    case 'sand_king_gust':
      if (targeted && !ally.magic_immunity && !status(actor, '巨蝎的突风')
          && !(fields.some(f => weatherName(f) === '天空圣域' && covers(f, ally))
            && (ally.race === '天使' || trait('天使兼属') || trait('随天之利')))) {
        return hint(94, '突风误伤', `开启巨蝎的突风后，我回合末若还挨着${who}，也会对其造成威力3的破魔伤害。`, cells);
      }
      break;
    case 'tenmon_time_chaos':
      if (!ally.magic_immunity && !immune(ally) && ally.stats?.speed > 1
          && !(trait('寒霜体质') && fields.some(f => weatherName(f) === '寒霜'))) {
        return hint(90, '全场减速', `时间混沌会让${who}也减3速。先看队友是否需要赶路。`, cells);
      }
      break;
    case 'shadow_ultimate_order':
      if (!ally.cannot_use_skills && ally.skills?.length) {
        return hint(95, '全场封技', `开启终极秩序会让${who}也用不了技能，直到我下次回合结束。`, cells);
      }
      break;
    case 'zero_energy_shield':
      if (targeted && touches(a.preview.cells, ally) && actor.statuses?.some(s => s.name === '新能源计数点' && s.amount > 0)) {
        return hint(83, '能源盾', `花1个新能源开盾。下个全局回合，${who}留在我周围5×5内，受伤时有一半机会免伤。`, cells);
      }
      break;
    case 'stance':
      if (within(actor, ally, 3) && !ally.mounted_on_unit_id) {
        return hint(81, '立场保护', `开启立场后，从我回合结束到下次回合开始，${who}留在我周围7×7内就能免伤。`, cells);
      }
      break;
    case 'insect_liberation_guard':
      if (within(actor, ally, 1) && !ally.mounted_on_unit_id) {
        return hint(78, '贴身减伤', `开启「虫之解放。守」，挨着我的${who}受到的伤害威力减2，敌人贴过来也能受益。`, cells);
      }
      break;
    default: {
      const danger = dangerousAreas[a.code];
      if (!danger || (a.code === 'chainsaw_storm' && trait('电锯风暴适应'))
          || (a.code === 'chemical_gas' && ally.name.includes('钢铁'))
          || (a.code === 'thorn_cannon' && (ally.name === '青鸟' || trait('随天之利')))) break;
      const enemies = units.filter(u => u.player_id != null && u.player_id !== actor.player_id);
      let clash = false;
      for (const p of patterns(a)) {
        if (!enemies.some(u => touches(p, u))) continue;
        if (!touches(p, ally)) return null;
        clash = true;
      }
      if (clash) return hint(a.code === 'hero_king_ea' ? 97 : 90, '避开队友',
        `用${a.name}覆盖敌人会波及${who}。${danger}。`, cells);
    }
  }
  return null;
}

const castle = [
  ['斩次六武冢', '普攻半破魔'], ['霞城枪士', '速加1，每轮至少能普攻两次'],
  ['紫炎之眼', '速加2并获得魔免'], ['火门六武冢', '守加1', '并自然回魔'],
  ['六武冢护卫', '爆发和正义执行改为每轮一次', '，还能自然回血'],
];

function castleAdvice(ctx, fields, skills, noRecovery) {
  const {actor, ally} = ctx;
  const general = actor.hero_code === 'excel_r177' ? actor : ally;
  if (general.hero_code !== 'excel_r177' || general.role !== '骑士') return null;
  const field = fields.find(f => f.source_unit_id === general.id && f.weather_name === '紫炎的霞城');
  if (!field) return null;
  const u = general === actor ? ally : actor;
  const [,bonus, recovery = ''] = castle.find(([trait]) => hasTrait(fields, u, trait)) ?? [];
  const benefit = skill(u, 'yaichi_wood_bow') ? '六武冢的木弓改为每轮一次'
    : bonus && bonus + (noRecovery || u.cannot_heal ? '' : recovery);
  if (!benefit) return null;
  if (!touches(field.cells, u)) {
    if (u !== actor || fields.some(f => f.weather_name === field.weather_name && touches(f.cells, u))) return null;
    return reposition(ctx, fields, p => contains(field.cells, p), '进入霞城', `走进紫炎的霞城，我的加成是${benefit}。`);
  }
  if (general === actor && skills.some(a => a.code === 'red_lion_change')
      && !fields.some(f => f !== field && f.weather_name === field.weather_name && touches(f.cells, u))) {
    return hint(94, '保留霞城', `${label(u)}在霞城内${benefit}。我转剑士会撤掉这片霞城。`, body(u));
  }
  return hint(35, '霞城加成', `留在紫炎的霞城内，${u === actor ? '我' : label(u)}${benefit}。`, body(ally));
}

function reposition(ctx, fields, allowed, caption, text) {
  const {actor} = ctx;
  if (actor.cannot_move || actor.cannot_normal_move || actor.mounted_on_unit_id || body(actor).length !== 1) return null;
  const avoid = ['刀锋无效化', 'EA消失区域', '大地的裂变', '电锯风暴', '大火葬余烬', '喷烟', '特级烟雾', '化学毒气', '青鸟荆棘'];
  const unsafe = fields.filter(f => avoid.includes(f.name));
  if (!ctx.stops) return null;
  const cells = closestStops(ctx.stops, p => allowed(p) && !unsafe.some(f => contains(f.cells, p)));
  return cells.length ? hint(61, caption, text, cells, 'move') : null;
}

// Most auras have no public owner ID. Match the bearer, radius and live cells
// together. A stationary area without a team marker cannot prove who cast it.
function auraAdvice(ctx, fields, source, u, noRecovery) {
  const {actor, ally} = ctx;
  const trait = t => hasTrait(fields, source, t);
  const name = label(source);
  const who = u === actor ? '我' : label(u);
  const live = (name, radius) => fields.find(f => f.name === name && f.cells?.length
    && (!f.source_unit_id || f.source_unit_id === source.id)
    && f.cells.every(p => near(source, p, radius)));
  function benefit(field, text, priority = 31, area = null) {
    if (!field) return null;
    const title = area ? `${name}周围${area}` : field.name.startsWith(name) ? field.name : `${name}的${field.name}`;
    if (touches(field.cells, u)) return hint(priority, area ? `${area}范围` : field.name, `${who}在${title}范围内，${text}。`, body(ally));
    if (u !== actor) return null;
    return reposition(ctx, fields, p => contains(field.cells, p), '进入范围', `走进${title}，${text}。`);
  }
  if (trait('天空圣域光环')) {
    const effect = weatherChange('天空圣域', u, fields, new Set());
    if (effect && !fields.some(f => weatherName(f) === '天空圣域' && !f.cells?.length && covers(f, u))) {
      return benefit(live('天空圣域', 5), effect.text, u === actor && ctx.available.some(a => a.code === 'vitality_blast') ? 76 : 37);
    }
  }
  if (trait('骑士号令')) return benefit(live('指挥骑士攻势', 2), '攻加1，离开就失效', 31, '5×5');
  if (u.mounted_on_unit_id) return null;
  if (trait('电子屏障光环') && !hasTrait(fields, u, '电子屏障光环')) {
    return benefit(live('电子屏障光环', 1), `受到的伤害威力减${u.race === '机甲' ? 2 : 1}，同名屏障不叠加`, 31, '3×3');
  }
  if (trait('丰收光环') && !noRecovery
      && !immune(u) && !u.cannot_heal && (u.hp < u.max_hp || u.mana < u.max_mana)) {
    return benefit(live('丰收光环', 5), '自己回合开始时可回1/4血和1魔', 31, '11×11');
  }
  if (trait('巨龙护卫') && within(source, u, 1) && !u.cannot_use_skills && !ctx.special?.('真男人模式')
      && !fields.some(f => ['白兵战', '天神的狂沙', '影。终极秩序'].includes(f.name))
      && skill(u, 'protection')?.extra_turn_uses_available && fields.some(f => f.name === '巨龙护卫')) {
    return hint(39, '额外保护', `${who}挨着巨龙，本回合还有一次额外免费保护的机会。`, body(ally));
  }
  if (skill(source, 'insect_liberation_guard')?.uses_this_battle > 0) {
    return benefit(live('虫之解放。守', 1), '每段伤害威力减2，最低为0');
  }
  if (skill(source, 'zero_energy_shield')?.uses_this_battle > 0) {
    const field = live('能源盾领域', 2);
    if (field && touches(field.cells, u)) return hint(35, '能源盾', `${who}在巨盾零式的能源盾范围内。开盾后的下一个全局回合才有机会免伤。`, body(ally));
  }
  if (u !== actor) return null;
  if (skill(source, 'stance')?.uses_this_battle > 0) {
    return benefit(live('立场', 3), '到翡翠下次回合开始前能免伤，附效仍可能生效');
  }
  if (skill(source, 'great_holy_light')?.uses_this_battle > 0 && !immune(u)) {
    return benefit(live('大圣光', 5), '在里面结束回合能加1守');
  }
  if (trait('污浊之伞') && skill(u, 'stealth') && touches(live('污浊之伞', 10)?.cells, u)) {
    return hint(38, '不能隐身', `在${name}周围21×21内，我的隐身也会失效。`, body(ally));
  }
  return null;
}

function activeFields(ctx, fields, noRecovery) {
  const {actor, ally, available} = ctx;
  const name = label(ally);
  const inside = name => fields.some(f => f.name === name && touches(f.cells, actor));
  if (skill(ally, 'hero_king_ea')?.uses_this_battle > 0
      && fields.some(f => f.name === 'EA消失区域' && f.active === false && touches(f.cells, actor))) {
    return hint(98, '离开EA', `我在EA范围内。施放者下次回合开始前得全身撤出，否则我也会永久消失。`, body(actor));
  }
  const friendlyDamage = !avoidsFriendlyDamage(ctx, fields, actor) && !actor.mounted_on_unit_id;
  if (friendlyDamage && skill(ally, 'chainsaw_storm')?.uses_this_battle > 0 && inside('电锯风暴') && !hasTrait(fields, actor, '电锯风暴适应')) {
    return hint(96, '离开风暴', `我也会被电锯风暴卷到。回合末还在里面，会受威力5的伤害，无视魔免。`, body(actor));
  }
  if (friendlyDamage && skill(ally, 'chemical_gas')?.uses_this_battle > 0 && inside('化学毒气') && !actor.name.includes('钢铁') && !actor.magic_immunity) {
    return hint(95, '撤出毒气', '钢铁司令的毒气也伤友军。我若在这里结束回合，可能失去1/4血。', body(actor));
  }
  if (friendlyDamage && skill(ally, 'great_funeral')?.uses_this_battle > 0 && inside('大火葬余烬') && !skill(actor, 'great_funeral')) {
    return hint(96, '离开余烬', '大火葬余烬也伤友军。我在这里结束回合会受威力5的伤害，穿过火区也有风险。', body(actor));
  }
  if (skill(ally, 'smoke_spray')?.uses_this_battle > 0 && inside('喷烟') && !actor.mounted_on_unit_id) {
    return hint(91, '撤出喷烟', '龙骑的喷烟里，友军也不能普攻或用主动技能。要出手就先离开烟区。', body(actor));
  }
  if (friendlyDamage && skill(ally, 'thorn_cannon')?.uses_this_battle > 0 && inside('青鸟荆棘') && actor.name !== '青鸟' && !hasTrait(fields, actor, '随天之利')) {
    return hint(92, '撤离荆棘', '青鸟的荆棘也伤友军。我下次进攻轮开始时若还在里面，会受威力3的破魔场地伤。', body(actor));
  }
  const weather = fields.filter(f => f.weather_name && covers(f, actor));
  const owned = key => weather.some(f => weatherName(f) === key && f.weather_owner_player_id === ally.player_id);
  const dust = weather.some(f => (f.name === '岩神沙尘' && hasTrait(fields, ally, '局部沙尘') && within(actor, ally, 4))
    || (f.name === '巨蝎沙尘' && status(ally, '巨蝎的突风') && within(actor, ally, 1)))
    || (owned('沙尘') && skill(ally, 'wind_sand'));
  if (dust && !actor.mounted_on_unit_id && !hasTrait(fields, actor, '随天之利') && !immune(actor)) {
    if (skill(actor, 'evasion')) return hint(91, '回避受限', `我和${name}同在沙尘里。普通回避少走1格，不能靠一格回避脱身。`, body(actor));
    if (actor.attribute !== '土') return hint(92, '沙尘伤害', `${name}带来的沙尘也伤友军。我在里面结束回合会受到沙尘伤害。`, body(actor));
    if (hasTrait(fields, actor, '沙尘自然回复') && !noRecovery && !actor.cannot_heal && !status(actor, '隐身')) {
      return hint(36, '沙尘回复', `留在${name}身边的沙尘里，自己回合开始时不隐身就能自然回复。`, body(ally));
    }
  }
  if (owned('电磁场') && skill(ally, 'electromagnetic_field') && available.some(a => a.mana_cost > 0)
      && !actor.mounted_on_unit_id && !hasTrait(fields, actor, '随天之利')) {
    return hint(actor.hp <= actor.max_hp / 8 ? 98 : 91, '付魔失血', `我方也受电磁场影响。我每次实付魔都要损失最大生命的1/8，零费不触发。`, body(actor));
  }
  if (owned('白兵战') && skill(ally, 'melee_warfare') && !hasTrait(fields, actor, '随天之利')) {
    return hint(35, '白兵战', '指挥骑士开启了白兵战。双方都不能用技能，物免也会失效。', body(ally));
  }
  if (owned('暴雨') && hasTrait(fields, ally, '古龙暴雨')) {
    const change = weatherChange('暴雨', actor, fields, new Set(weather.map(weatherName).filter(n => n !== '暴雨')));
    if (change) return hint(32, '暴雨', `海龙在场带来暴雨，我${change.text}。`, body(ally), change.priority >= 90 ? 'danger' : 'support');
  }
  // Do not attribute another side's weather or a local zone of unknown
  // origin to this teammate. The permanent field need not uniquely identify
  // the original caster, so describe the current effect, not who cast it.
  for (const s of ally.skills || []) {
    const key = casts[s.code];
    if (!key || !owned(key) || !(s.uses_this_battle > 0) || ['电磁场', '王者的看破', '沙尘', '暴雨'].includes(key)
        || ['water_home', 'sun_wheel_summon', 'python_poison_spread'].includes(s.code)) continue;
    const current = new Set(weather.map(weatherName).filter(n => n !== key));
    const change = weatherChange(key, actor, fields, current, noRecovery);
    if (!change) continue;
    const risk = change.priority >= 90;
    return hint(risk ? 38 : 34, key, `我方的${key}还在生效，我${change.text}。`, body(ally), risk ? 'danger' : 'support');
  }
  return null;
}

export function weatherAdvice(ctx) {
  const {actor, ally, battle, available} = ctx;
  const fields = (battle.field_effects || []).filter(f => f.active !== false || f.name === 'EA消失区域');
  const noRecovery = ctx.special?.('老一套对我没用') || fields.some(f => f.name === '光与暗之龙：暗态禁回魔');
  for (const [source, u] of [[actor, ally], [ally, actor]]) {
    if (source.hero_code === 'excel_r269' && u.traits?.length && within(source, u, 1) && blade(fields, u)) {
      return hint(98, '特性失效', `刀锋剑士也会压制队友的特性。${u === actor ? '我' : label(u)}离开他身边的八格就能恢复。`, body(ally));
    }
  }
  const skills = available.filter(a => a.kind === 'skill' && !actor.cannot_use_skills
    && (a.mana_cost === 0 || a.mana_cost <= (a.mana_payer_unit_id
      ? ctx.units.find(u => u.id === a.mana_payer_unit_id)?.mana : actor.mana)));
  const current = new Set(fields.filter(f => f.weather_name && covers(f, ally)).map(weatherName));
  let best = null;
  function consider(value) {
    if (value && (!best || value.priority > best.priority)) best = value;
  }
  for (const a of skills) consider(casts[a.code] ? upcomingWeather(a, ctx, fields, current, noRecovery) : fieldAction(a, ctx, fields));
  if (fields.length) {
    consider(activeFields(ctx, fields, noRecovery));
    consider(castleAdvice(ctx, fields, skills, noRecovery));
    consider(auraAdvice(ctx, fields, ally, actor, noRecovery));
    consider(auraAdvice(ctx, fields, actor, ally, noRecovery));
  }
  return best;
}
