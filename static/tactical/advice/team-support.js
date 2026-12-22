// Suggestions are about one teammate at a time. Never turn an enemy-only
// skill, a previewed bystander or a mount's rider into an allied recipient.
import { body, near, targets, trait } from './team-geometry.js';

const label = u => u.hero_code === 'excel_r045' ? '岩石兵' : u.name.split('。').pop();
const status = (u, name) => u.statuses?.find(s => s.name === name);
const counter = (u, name) => u.status_effects?.find(s => s.counter?.name === name)?.counter;
const contains = (cells, p) => cells?.some(q => q.x === p.x && q.y === p.y);
const covers = (cells, u) => body(u).some(p => contains(cells, p));
const hint = (priority, caption, text, cells) =>
  ({priority, caption, text, cells, tone:priority >= 90 ? 'danger' : 'support'});
const noRecovery = ctx => ctx.special?.('老一套对我没用') ?? ctx.battle.field_effects?.some(f =>
  f.name?.startsWith('BP特殊模式：') && f.name.includes('老一套对我没用'));
const darkField = battle => battle.field_effects?.some(f => f.name === '光与暗之龙：暗态禁回魔' && f.active !== false);

// These previews name a destroyed body and its own legal landings. A union
// of the cells across all candidates can include spots too small for it.
const revival = {
  sacrifice_ritual: name => `花4魔力点用献祭仪式召回${name}。魔会回满，血上限只有1/4。`,
  snake_rebirth: name => `花5个毒蛇计数点用复生召回${name}，满血满魔，本回合不能行动。`,
  electronic_repair: name => `用电子维修把${name}召回身边，满血满魔。`,
  leopard_lotus: name => `王者的莲坐能召回${name}，我会攻加1、守加2、速减3。`,
  shadow_apocalypse: name => `默示录要付1/4血。成功召回${name}后，这回合就能行动。`,
  spirit_medium: name => `灵媒术能召回${name}。我的现血减半，队友不能离开我周围9×9格。`,
};

export function revivalAdvice({actor, available, battle}) {
  if (actor.cannot_use_skills || status(actor, '心眼封锁') || !battle.destroyed_units?.length) return null;
  for (const a of available) {
    const selection = a.preview?.selection;
    if (a.kind !== 'skill' || !revival[a.code] || selection?.mode !== 'revive_unit_cell') continue;
    for (const item of selection.candidates ?? []) {
      const dead = battle.destroyed_units.find(u => u.id === item.id && u.player_id === actor.player_id
        && u.hero_code && !u.alive && !u.banished && !u.is_clone && !u.is_summon && !u.is_army_soldier);
      if (!dead || battle.units.some(u => u.id === dead.id)) continue;
      const cells = item.cells?.filter(p => contains(a.preview.cells, p));
      if (!cells?.length) continue;
      if (a.code === 'shadow_apocalypse' && actor.hp <= actor.max_hp / 4) {
        return hint(95, '召回代价', `默示录要付1/4血。我若因此被破坏，就无法召回${label(dead)}。`, cells);
      }
      return hint(89, '召回队友', revival[a.code](label(dead)), cells);
    }
  }
  return null;
}

// Some skills pay points without declaring mana_point_cost on their public
// skill entry. The amounts here mirror the resource panel's custom costs.
const customPoints = {focus_reset:3, mimic_skill:1, deceptive_space:1, messenger_reincarnation:2, black_arm_toggle:1};
const usableAgain = s => !s.cooldown_remaining && (!s.max_uses_per_battle
  || s.uses_this_battle < s.max_uses_per_battle + (s.additional_battle_uses || 0));

function chant(ally) {
  const name = label(ally);
  const before = ally.mana_points;
  const limit = counter(ally, '魔力点')?.limit ?? (trait(ally, '噬血魔力点') ? 8 : Infinity);
  const after = Math.min(limit, before + 2);
  if (!(after > before)) return null;
  const prefix = `吟唱能让${name}的魔力点从${before}增到${after}，`;
  const tip = (p, effect) => hint(p, '补魔力点', prefix + effect + '。', body(ally));
  if (trait(ally, '八点魔力点防护') && before < 8 && after >= 8) return tip(86, '达到免疫技能伤害的门槛');
  if (trait(ally, '血咒永久化') && before < 3 && after >= 3) return tip(85, '新挂的血咒可以永久叠加');
  let next;
  for (const s of ally.skills ?? []) {
    if (!usableAgain(s)) continue;
    const cost = s.mana_point_cost ?? customPoints[s.code];
    if (cost > before && cost <= after && (!next || cost > next.cost)) next = {s, cost};
  }
  if (next) return tip(84, `凑够${next.s.name}所需的${next.cost}点`);
  if (ally.skills?.some(s => s.code === 'deadly_bow' && usableAgain(s))) return tip(77, `致命之弓就能按攻${after}结算`);
  if (ally.skills?.some(s => s.code === 'origin_burst')) return tip(77, '起源爆发可先补魔回血，再用余点扩大范围');
  if (trait(ally, '聚变爆炸')) return tip(63, '破坏时聚变爆炸的攻值也会提高');
  return null;
}

const energyCosts = {
  special_thrust:1, special_shuriken:2, special_draw_blade:1, abyss_phase_shift:3,
  zero_energy_shield:1, zero_ton_charge:3, zero_energy_wave:2, electromagnetic_dust:1,
  energy_quantization:2, magnetic_move:1, crocodile_hook:1, crocodile_vector_rise:1,
  aaron_healing_wave:4, aaron_energy_wave:4, robin_energy_armor:3, robin_cursed_armor:3,
};

function energy(actor, ally, transfer) {
  const pool = counter(ally, '新能源计数点');
  if (!pool || !trait(ally, '新能源容量')) return null;
  const points = transfer ? counter(actor, '新能源计数点')?.value : 1;
  const amount = Math.min(pool.limit - pool.value, points);
  if (!(amount > 0)) return null;
  const skill = ally.skills?.find(s => usableAgain(s) && energyCosts[s.code] > pool.value
    && energyCosts[s.code] <= pool.value + amount);
  const count = skill ? energyCosts[skill.code] - pool.value : amount;
  const give = transfer ? `用能源交换转给${label(ally)}${count}点新能源` : `给${label(ally)}加1点新能源`;
  if (skill) return hint(83, '补新能源', `${give}，就凑够${skill.name}所需的${pool.value + count}点。`, body(ally));
  if (trait(ally, '深渊追猎')) return hint(78, '新能源增攻', `${give}，深渊追猎能多加${count}攻。`, body(ally));
  return hint(68, '补新能源', `${give}，可从${pool.value}点增到${pool.value + amount}点，上限${pool.limit}点。`, body(ally));
}

function ignoresSkill(ally, fields, units) {
  return trait(ally, '友技暂存') || trait(ally, '亚历山大技能效果免疫') || trait(ally, '北境技能效果免疫')
    || trait(ally, '世界之种技能效果免疫') || status(ally, '烈火罩')?.extra_health > 0
    || (trait(ally, '寒霜体质') && fields.some(f => f.weather_name === '寒霜' && f.active !== false))
    || (trait(ally, '邻种守护') && units.some(u => u.player_id === ally.player_id && u.name === '魔种'
      && u.position && u.alive && near(u, ally, 1)));
}

// [base HP, current mana]. A full restore uses only the missing amount.
// Heal reversal by race is specific to HealSkill and the two variants.
const restores = {
  heal:[.25,0], add_health:[.25,0], mage_recovery:[.25,1], punisher_heal:[.25,1],
  recover_mana:[0,1], add_mana:[0,1], blood_dance:[.25,1], team_heal:[.25,0],
  seamless_heal:[Infinity,0], soul_bamboo_light:[Infinity,0], holy_song:[Infinity,Infinity],
  secret_medicine:[.75,0], mind_supply:[0,3], mipa_recover:[.5,1], ancient_repair:[.25,1],
  magus_emblem:[.5,2], niyam_nature:[Infinity,Infinity],
};
const areaHealing = new Set(['magus_emblem','crimson_assistant_wind','hysterical_god_wind',
  'hysterical_heaven_fire','hysterical_heaven_wrath']);
const beast = u => trait(u, '心月兽化') && u.race === '兽人';
const amountText = n => ({0.25:'1/4',0.5:'1/2',0.75:'3/4'}[n] ?? String(+n.toFixed(4)));

function recovery(ctx, action, [hp, mana], cells = body(ctx.ally)) {
  const {actor, ally, team, units, battle} = ctx;
  const name = label(ally), code = action.code;
  const tip = (p, title, text) => hint(p, title, text, cells);
  const race = ally.attribute === '暗' ? '暗属性' : ['灵体','恶魔'].includes(ally.race) && ally.race;
  const reversed = race && ['heal','add_health','mage_recovery'].includes(code);
  if (reversed && !team.some(u => trait(u, '影神血逆转') && near(u, ally, 4))) {
    return tip(96, '回血反转', `${name}是${race}，我的${action.name}会转成1/4血的伤害，别用它救急。`);
  }
  if (noRecovery(ctx) || status(ally, '病医仪式') || status(ally, '蔷薇禁回')) return null;
  const suppressed = units.some(u => u.player_id !== actor.player_id && u.alive && !u.banished && u.position
    && ((trait(u, '压制回复') && near(u, ally, 3)) || status(u, '影神召唤禁疗')));
  if (ally.cannot_heal || suppressed || trait(ally, '赌徒不失血')) {
    hp = 0;
    if (code === 'mage_recovery') mana = 0;
  }
  if (ally.mana > 0 && status(ally, '恶意回魔后遗症')) mana = 0;
  if (beast(ally) || (beast(actor) && ['secret_medicine','mind_supply'].includes(code))) {
    const loss = hp && (hp !== Infinity || ally.hp < ally.max_hp) ? '回血反而会扣血'
      : mana && ally.mana > 0 && (mana !== Infinity || ally.mana < ally.max_mana) ? '回魔反而会扣魔' : null;
    return loss ? tip(97, '兽化反转', `心月还在兽人形态，用${action.name}给${name}${loss}。`) : null;
  }
  if (darkField(battle)) mana = 0;
  const wound = Math.max(0, ...(ally.statuses ?? []).map(s => s.unrecoverable_hp || 0));
  const scale = status(ally, '虚灵') ? 2 : 1;
  const healed = Math.min(hp * scale, Math.max(0, ally.max_hp - wound - ally.hp));
  const gained = Math.min(mana * scale, Math.max(0, ally.max_mana - ally.mana));
  if (healed > 0 && status(ally, '幻变魅影')) {
    return tip(95, '治疗转移', `${name}中了幻变魅影。施术者还在场时，${action.name}的回血会转给对方。`);
  }
  if (gained > 0 && ally.mana === 0 && trait(ally, '零魔超频')) {
    return tip(92, '零魔加成', `${name}现在魔为0，攻守速各加2。用${action.name}补魔会让三项各降2。`);
  }
  if (action.kind === 'attack' && trait(ally, '受攻击蓄能') && (healed || gained)) {
    const tax = healed && trait(ally, '回血耗点');
    const benefit = tax ? '实际回血再扣1点，合计多1点' : gained ? '还能回魔' : '还能回血';
    return tip(86, '普攻蓄能', `我普攻支援${name}会先加2魔力点，${benefit}。`);
  }
  if (healed && trait(ally, '回血耗点') && ally.mana_points === 2) {
    return tip(96, '留点巨大化', `${name}正好有2魔力点。实际回血会扣1点，暂时不够巨大化。`);
  }
  const wind = code === 'attack' && trait(actor, '风壁赠予') && !status(ally, '风壁计数点');
  if (!healed && !gained && !wind && code !== 'ancient_repair') return null;
  if (healed && ally.hp === ally.max_hp / 4 && ally.skills?.some(s => s.code === 'soul_bamboo_light')) {
    return tip(91, '留住竹光', `${name}正好剩1/4血，用${action.name}抬血会失去施放魂之竹光的条件。`);
  }
  const full = healed > 0 && ally.hp + healed >= ally.max_hp;
  const lifesaver = full && ['满血半血保命','地缝竹满血续命','满血灵体续命','满血影神不灭'].some(t => trait(ally, t));
  const urgent = healed && ally.hp <= ally.max_hp / 2;
  const benefit = [healed && (full ? '回满血' : `回${amountText(healed)}血`), gained && `回${amountText(gained)}魔`]
    .filter(Boolean).join('、');
  if (code === 'blood_dance') return tip(urgent ? 86 : 73, '噬血之舞',
    `噬血之舞能给${name}${benefit}。到我下回合开始前，我们都不能移动或用位移技能。`);
  if (code === 'niyam_nature') return tip(urgent ? 84 : 73, '全队回复', `自然有一半机会回复全队，成功时${name}能${benefit}。`);
  if (wind) return tip(81, '风壁计数', `普攻${name}不造成伤害，${gained ? `能回${amountText(gained)}魔，` : ''}还能留一个计数点供风壁远程保护。`);
  if (code === 'ancient_repair') return tip(urgent ? 86 : 73, '机甲修整',
    `万古的修整能让${name}${benefit ? benefit + '，并让' : ''}随机一项能力加1，持续到队友下回合结束。`);
  const source = action.kind === 'attack' ? '普攻支援' : action.name;
  const prefix = `${source}能给${name}${benefit}`;
  if (reversed && healed) return tip(86, '友伤转治疗', `${name}在影神周围9×9内。${source}原本会造成的友方伤害能转回治疗。`);
  if (lifesaver) return tip(88, '满血保命', `${prefix}，恢复满血时抵住致命伤的条件。`);
  if (code === 'holy_song') return tip(urgent ? 87 : 75, '圣歌', `${prefix}，还会重置本轮普攻和非大招技能的使用次数。`);
  if (gained && ally.mana < 0 && trait(ally, '魔之负债')) {
    return tip(78, '偿还魔债', `${name}欠${amountText(-ally.mana)}魔。用${source}能减轻属性惩罚，欠魔还清后普攻也会失去破魔吸魔。`);
  }
  if (gained && trait(ally, '蕾米不灭') && ally.mana <= 1) {
    return tip(87, '不灭留魔', `${prefix}。蕾米受致命伤时要扣1魔，扣完还有魔才能保命。`);
  }
  if (gained && !ally.cannot_use_skills && !ctx.special?.('真男人模式')) {
    const reserve = ally.skills?.find(s => s.timing === 'passive' && usableAgain(s) && !s.extra_turn_uses_available
      && !s.mana_payer_unit_id && !s.variable_mana_cost && s.mana_cost > ally.mana && s.mana_cost <= ally.mana + gained);
    if (reserve) return tip(urgent ? 86 : 79, '留魔连锁', `${prefix}，凑够${reserve.mana_cost}魔留给${reserve.name}。`);
  }
  const extra = code.startsWith('hysterical_') ? '，同一区域的敌人还会受到伤害'
    : action.kind === 'attack' ? '，消耗一次普攻' : scale === 2 ? '，虚灵让回复量翻倍' : '';
  return tip(urgent ? 85 : healed && gained ? 80 : 76, healed ? '补血' : '补魔', prefix + extra + '。');
}

// The emblem is a ground selection without unit IDs. Other patterns also
// supply a recipient list. Highlight one actual selectable shape, never the
// union of all possible aim cells. Prefer sharing it with the caster.
function areaAdvice(ctx, action) {
  const {actor, ally} = ctx;
  const {code, preview} = action;
  if (code !== 'magus_emblem' && !targets(action, ally)) return null;
  if (!covers(preview.cells, ally)) return null;
  const choice = preview.selection;
  const patterns = choice?.mode === 'choice_pattern' ? choice.choices?.[0]?.patterns : choice?.patterns;
  let cells;
  for (const shape of patterns ?? []) {
    if (!covers(shape, ally)) continue;
    cells = shape;
    if (covers(shape, actor)) break;
  }
  if (!cells) return null;
  if (code === 'crimson_hexagram') return hint(74, '六芒阵',
    `用天降六芒阵罩住${label(ally)}。阵内我方攻守各加1，敌方各减1。`, cells);
  return recovery(ctx, action, restores[code] ?? [ally.max_hp / 4, code === 'crimson_assistant_wind' ? 1 : 0], cells);
}

function cleanse(ally, units) {
  // A field or innate restriction is not a removable status. Use actual
  // visible status rows and their public origins, never a unit flag alone.
  const effect = ally.status_effects?.find(row => status(ally, row.name) && (
    row.flags?.some(f => ['cannot_move','cannot_normal_move','cannot_heal','cannot_attack','cannot_use_skills'].includes(f))
    || row.name === '泼油计数点'
    || units.some(u => u.id === row.source_unit_id && u.player_id !== ally.player_id)));
  return effect ? hint(87, '清除不利状态', `净魂能替${label(ally)}清掉${effect.name}等不利状态。`, body(ally)) : null;
}

function buffAdvice(ctx, action) {
  const {actor, ally, units} = ctx;
  const name = label(ally);
  const tip = (p, text, title = action.name) => hint(p, title, text, body(ally));
  const affectsFoes = () => units.some(u => u.player_id !== actor.player_id && targets(action, u));
  switch (action.code) {
    case 'chant': return chant(ally);
    case 'special_new_energy': return energy(actor, ally, false);
    case 'special_energy_exchange': return energy(actor, ally, true);
    case 'assassin_soul_cleanse': return cleanse(ally, units);
    case 'calm':
      if (ally.statuses?.some(s => ['铁枷锁减速','吹雪削守','泰山压顶减速','诅咒护甲'].includes(s.name))
          && !status(ally, '镇定归原')) {
        return tip(76, `镇定能压下${name}已有的临时能力减益，同类加成也会一起失效。`);
      }
      break;
    case 'miracle_purification': {
      const lost = ally.traits?.some(t => t.name !== '飞行');
      if (lost) return tip(92, `对${name}用净化会让它只保留飞行，失去其他全部特性。`, '特性替换');
      if (!trait(ally, '飞行')) return tip(74, `${name}现在没有特性，净化可以赋予飞行。`);
      break;
    }
    case 'defend_twice':
    case 'blood_guard':
    case 'defense_one':
      if (!status(ally, action.name)) return tip(70,
        `用${action.name}给${name}加1守，持续${action.code === 'defend_twice' ? 1 : 2}轮。`, '加守');
      break;
    case 'baptism':
      if (ally.race === '人类' && !ally.magic_immunity) return tip(72, `${name}是人类，我能用洗礼给队友1轮魔免。`);
      break;
    case 'blood_art':
    case 'shadow_attack_up':
      if (!status(ally, action.code === 'blood_art' ? '噬血术' : '末世神攻+1')) {
        return tip(71, `用${action.name}让${name}攻加1，持续2轮。`, '加攻');
      }
      break;
    case 'ice_thorns': {
      const layers = status(ally, '菱撒')?.layers || 0;
      if (layers < 3) return tip(77, `${layers ? '再' : ''}给${name}施放菱撒，受到敌方攻技影响时能按攻${3 + layers}反击。`);
      break;
    }
    case 'acupoint':
      if (!ally.statuses?.some(s => s.name.startsWith('点穴·'))) return tip(71, `点穴能让${name}随机一项能力加1，持续到队友下回合结束。`);
      break;
    case 'giant_regeneration':
      if (actor.hp > .25 && !status(ally, '超强再生能力') && (ally.hp < ally.max_hp || ally.mana < ally.max_mana)
          && !beast(ally) && !ally.cannot_heal && !status(ally, '病医仪式')
          && !noRecovery(ctx) && !darkField(ctx.battle)) {
        return tip(75, `我用1/4血换超强再生能力，${name}接下来4次回合开始时能多回1/4血和1魔。`, '持续回复');
      }
      break;
    case 'giant_guard_roar':
      if (!status(ally, '龙吼。守')) return tip(81, `龙吼。守能让${name}守速各加1，普攻和伤害技能也能半破魔。`);
      break;
    case 'dragon_mark':
      if (!status(ally, '龙纹')) return tip(79,
        `龙纹能让${name}魔上限和速各加2，获得4轮自然回魔。${affectsFoes() ? '范围内的敌方古龙也会受益。' : ''}`);
      break;
    case 'gladiator_soul':
      if (!status(ally, '剑斗之魂')) return tip(75,
        `剑斗之魂能让${name}攻和魔上限各加1，持续3轮。${affectsFoes() ? '相邻敌人也可能受益。' : ''}`);
      break;
    case 'kotaro_fantian_gate':
      if (!status(ally, '樊天门')) return tip(82, `给${name}开樊天门，攻守速永久各加1，六刀流也不再降攻。`);
      break;
    case 'electronic_multiform_dragon':
      if (action.preview.granted_skill_codes?.length) return tip(81, `电子多变龙能把我的能力加给${name}，每项最高到10，还能让队友借用我的技能。`, '机甲强化');
      break;
    case 'electronic_transfer':
      if (action.preview.selection?.options?.length) return tip(71, `电子传导能把我的一项能力永久转给${name}，我减1，队友加1。`);
      break;
    case 'shield_horn':
      return tip(75, `号角能清除${name}的能力减益，再加1速，持续3轮。${affectsFoes() ? '敌方巨盾也会受益。' : ''}`);
    case 'shield_pardon':
      if (!status(ally, '巨盾特赦令命运') && ally.hp <= ally.max_hp / 2) return tip(90,
        `对${name}用特赦令有三分之一机会变成受伤即毁，也可能免伤或没有效果。`, '特赦风险');
      break;
    case 'gina_mortal_gift': {
      if (status(ally, '凡人的施舍')) return tip(91, `${name}已有凡人的施舍。再用一次会撤销原来的加成。`, '撤销增益');
      const labels = {attack:'攻', defense:'守', speed:'速', attack_range:'范', max_mana:'魔上限'};
      const groups = new Map();
      for (const [key, text] of Object.entries(labels)) {
        const value = ally.stats?.[key];
        if (Number.isFinite(value)) groups.set(value, [...(groups.get(value) ?? []), text]);
      }
      const group = [...groups.values()].sort((a,b) => b.length - a.length)[0];
      if (group?.length > 1) return tip(78, `${name}的${group.join('、')}同值，可以用凡人的施舍一次各加1。`, '同值加成');
      return tip(70, `用凡人的施舍给${name}的一项能力加1。再次施放会撤销加成。`, '能力加成');
    }
    case 'shadow_spear':
      if (!status(ally, '影神力。神枪') && !ally.cannot_attack) return tip(75, `给${name}施放影神力。神枪，让下一次攻击半破魔。`, '半破魔');
      break;
    case 'robin_energy_armor':
      if (!status(ally, '能源护甲') && !beast(ally) && !noRecovery(ctx)) return tip(78,
        `花3点新能源给${name}装能源护甲。3轮内守加1，每个敌方武将回合末能回1/4血。`);
      break;
    case 'robin_sunlight':
      if (!status(ally, '炎阳普照')) return tip(72, `炎阳普照能给${name}加3守，持续3轮。施放后我本轮不能再普攻。`);
      break;
    case 'medical_ritual':
      if (!status(ally, '病医仪式')) return tip(94,
        `病医仪式会把${name}压到满血的1/16。3轮内攻守速各加2，免伤也禁回复。`, '压低血量');
      break;
    case 'malicious_mana':
      if (!status(ally, '恶意回魔后遗症') && ally.mana < ally.max_mana) return tip(93,
        `恶意回魔会让${name}暂时不能回魔，每个本人回合末还要扣3魔，直到清零。`, '回魔代价');
      break;
    case 'stimulant':
      if (!status(ally, '兴奋剂')) return tip(90, `兴奋剂先给${name}加2攻，之后每个本人回合开始减1攻，最多降到原攻减4，最低1。`, '攻值衰减');
      break;
    case 'ethereal_form':
      if (!status(ally, '虚灵') && !ally.physical_immunity) return tip(72,
        `虚灵能给${name}两轮物免，回复量翻倍。代价是不能普攻，受到的生命伤害也翻倍。`);
      break;
    case 'vain_giant_shadow':
      if (!status(ally, '虚荣巨影')) return tip(90, `虚荣巨影给${name}加2攻，也会让队友4轮不能普攻。`, '禁攻代价');
      break;
    case 'meteor_equal_pain':
      if (actor.hp > ally.hp && ally.hp < ally.max_hp && !ally.body_cell_health && !actor.body_cell_health) {
        return tip(74, `剑术。痛分可以把我和${name}的现血平分。救队友也会降低我的血量。`, '平分现血');
      }
      break;
  }
  return null;
}

function skillAdvice(ctx, action) {
  const {actor, ally} = ctx;
  const {code, preview} = action;
  if (!preview) return null;
  if (areaHealing.has(code) || code === 'crimson_hexagram') return areaAdvice(ctx, action);
  if (code === 'niyam_nature' && preview.requires_target === false) return recovery(ctx, action, restores[code]);
  if (code === 'niyam_transcend' && preview.requires_target === false && !status(ally, '尼亚姆超越')) {
    return hint(71, '全队强化', `超越有一半机会让包括${label(ally)}在内的队友攻守各加2，持续1轮。`, body(ally));
  }
  if (code === 'angel_wings' && targets(action, actor) && covers(preview.secondary_cells, ally)
      && !ally.physical_immunity && !status(actor, '天使之翼')) {
    return hint(76, '天使之翼', `开启天使之翼后，${label(ally)}留在我周围5×5格内就有物免，持续3轮。`, body(ally));
  }
  if (code === 'great_holy_light' && targets(action, actor) && near(actor, ally, 5)
      && !ctx.battle.field_effects?.some(f => f.name === '大圣光')) {
    return hint(56, '大圣光', `我开大圣光后，${label(ally)}在我周围11×11格内结束自己的回合就能加1守。`, body(ally));
  }
  if (code === 'koala_angry_table' && preview.requires_target === false && near(actor, ally, 2)
      && ctx.available.some(a => a.kind === 'attack' && ctx.units.some(u => u.player_id !== actor.player_id && targets(a, u)))) {
    return hint(78, '愤怒掀桌', `先用愤怒掀桌！我和${label(ally)}都在范围内，我每完成一次普攻，我们就各加1攻。`, body(ally));
  }
  if (!targets(action, ally)) return null;
  if (code === 'heat_conduction') {
    const options = preview.selection?.choices?.filter(o => o.patterns?.some(shape => covers(shape, ally))) ?? [];
    for (const mode of ['heal','mana']) {
      if (!options.some(o => o.code === mode)) continue;
      const tip = recovery(ctx, action, mode === 'heal' ? [.25,0] : [0,1]);
      if (tip) return tip;
    }
    return null;
  }
  return restores[code] ? recovery(ctx, action, restores[code]) : buffAdvice(ctx, action);
}

export function supportAdvice(ctx) {
  const {actor, ally, available, battle, units} = ctx;
  if (ally.mounted_on_unit_id || ally.cannot_be_targeted || status(ally, '终结') || status(ally, '代行契约附着')) return null;
  const skills = !actor.cannot_use_skills && !status(actor, '心眼封锁') && available.filter(a => a.kind === 'skill');
  let best = null;
  const offer = item => {
    if (item && (!best || item.priority > best.priority)) best = item;
  };
  if (skills?.length) {
    if (trait(ally, '紫晶战意')) offer(hint(38, '紫晶战意',
      `我每施放一次技能，${label(ally)}攻守各加1，持续到队友下回合开始。`, body(ally)));
    if (!ignoresSkill(ally, battle.field_effects ?? [], units)) {
      for (const action of skills) offer(skillAdvice(ctx, action));
    }
  }
  if (!actor.cannot_attack && !status(ally, '共鸣额外生命')) {
    for (const action of available) {
      if (action.kind !== 'attack' || !targets(action, ally)) continue;
      if (action.preview.allied_heal_target_ids?.includes(ally.id)) offer(recovery(ctx, action, [.25,0]));
      if (action.code === 'attack' && (trait(actor, '风壁赠予') || trait(actor, '魔使普攻供魔'))) {
        offer(recovery(ctx, action, [0,1]));
      }
    }
  }
  return best;
}
