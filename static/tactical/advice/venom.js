import { aligned, body, counterRisk, distance, near, status, targets, trait } from './team-geometry.js';

// The two permanent counters have separate effects. A snapshot contains one
// status per point and may also contain the grouped display counter.
function points(unit, name) {
  return unit.statuses?.filter(s => s.name === name).length
    || unit.status_effects?.find(s => s.counter?.name === name)?.counter.value || 0;
}
const snakes = u => points(u, '毒蛇计数点');
const venom = u => points(u, '剧毒计数点');
const visible = u => u?.id && u.position && u.alive !== false && !u.banished && !u.destroyed
  && u.occupied_cells?.length !== 0 && (u.stealth_revealed || !status(u, '隐身'));
const hero = u => visible(u) && !u.is_summon && !u.is_clone && !u.is_army_soldier;
const special = (battle, name) => battle.field_effects?.some(f => f.active !== false
  && f.name?.startsWith('BP特殊模式：') && f.name.includes(name));
const inReach = (from, to, battle) => special(battle, '真回合制') || body(from).some(p => body(to).some(q =>
  aligned(p, q) && distance(p, q) <= from.stats?.attack_range));
const covered = (cells, u) => cells?.some(p => body(u).some(q => distance(p, q) === 0));
const vulnerable = u => !u.magic_immunity && !status(u, '终结');
const canMark = u => vulnerable(u) && !status(u, '烈火罩') && !trait(u, '亚历山大技能效果免疫')
  && !trait(u, '世界之种技能效果免疫') && !trait(u, '北境技能效果免疫');
const drainable = u => canMark(u) && u.mana > 0 && !trait(u, '加西亚免吸魔')
  && !trait(u, '无法被吸魔') && !status(u, '山神术。室王');
const hint = (slot, priority, tone, caption, cells, text) => ({slot, priority, tone, caption, cells, text});

// Only the active unit has an action preview. For other units describe
// conditional risks or synergies, never a guaranteed follow-up.
function ready(u, code) {
  const s = u.skills?.find(s => s.code === code);
  return s && !s.disabled_reason && !u.cannot_use_skills && !status(u, '心眼封锁')
    && !(s.timing === 'active' && status(u, '大羽毛扇封技')) && !(s.cooldown_remaining > 0)
    && !(s.max_uses_per_turn != null && s.uses_this_turn >= s.max_uses_per_turn)
    && !(s.max_uses_per_battle != null && s.uses_this_battle >= s.max_uses_per_battle)
    && u.mana >= (s.mana_cost ?? 0);
}

function threat(actor, foe, battle) {
  const cells = body(foe);
  switch (foe.hero_code) {
    case 'excel_r282':
      if (snakes(actor) && !actor.name.includes('毒蛇') && near(foe, actor, 3) && trait(foe, '毒蛇王守备压制')) {
        return hint(1, 91, 'danger', '压制来源', cells,
          `身上有${snakes(actor)}点毒蛇，在维诺周围7×7内每点降1守，最低到1。`);
      }
      break;
    case 'excel_r283':
      if (venom(actor) && drainable(actor) && inReach(foe, actor, battle) && ready(foe, 'double_snake_bite')) {
        return hint(0, 92, 'danger', '蛇的狂咬', cells,
          `身上有${venom(actor)}点剧毒，还在双头蛇范内。狂咬每点能吸1魔。`);
      }
      if (venom(foe) && trait(foe, '双头蛇剧毒护身')) {
        return hint(1, 85, 'danger', '剧毒护身', cells,
          `双头蛇有${venom(foe)}点剧毒，每花1点就能挡掉一次伤害。`);
      }
      break;
    case 'excel_r284':
      if (vulnerable(actor) && inReach(foe, actor, battle) && ready(foe, 'python_big_fang')) {
        return hint(0, 91, 'danger', '大牙威胁', cells, '还在巨蟒的大牙范内。这招破魔又不能回避，用后它就不能再普攻。');
      }
      if (venom(foe) && trait(foe, '巨蟒剧毒护甲')) {
        return hint(1, 77, 'danger', '剧毒护甲', cells, `巨蟒有${venom(foe)}点剧毒，每点加1守，真正扣血才会少1点。`);
      }
      break;
    case 'excel_r285':
      if (ready(foe, 'counter_fang') && inReach(foe, actor, battle) && !special(battle, '真男人模式')) {
        return hint(0, 93, 'danger', '反击的毒牙', cells, '响尾蛇的反击毒牙已就绪。在它范内，普攻或主动技能可能整次被取消。');
      }
      break;
    case 'excel_r286':
      if (!snakes(foe)) break;
      if (snakes(actor) && vulnerable(actor) && ready(foe, 'black_snake_disease')) {
        return hint(1, 92, 'danger', '黑蛇病', cells, `身上有${snakes(actor)}点毒蛇，黑蛇病就按攻${snakes(actor)}结算，拉远也躲不开。`);
      }
      if (trait(foe, '蛇点保命')) {
        return hint(0, 84, 'danger', '留点挡伤', cells, `蛇神有${snakes(foe)}点毒蛇，每花1点能抵一次伤害，也会少1点用来复生。`);
      }
  }
  return null;
}

function pythonAdvice({actor, subject, units, foes, action, skill, canHit, attacks, battle}) {
  const fang = action('python_big_fang');
  const spread = skill('python_poison_spread');
  if (!fang && !action('python_poison_spread')) return null;
  const victims = skill('python_big_fang') ? foes.filter(u => vulnerable(u) && targets(fang, u)) : [];
  const ally = subject.id !== actor.id;
  const partners = (ally ? [subject] : units).filter(u => u.hero_code === 'excel_r283' && hero(u)
    && u.player_id === actor.player_id && ready(u, 'double_snake_bite'));
  const shared = victims.find(u => drainable(u) && u.mana > venom(u) && partners.some(p => inReach(p, u, battle)));
  if (shared) {
    const tip = hint(1, 87, 'attack', '大牙接狂咬', body(shared), counterRisk(actor, shared, battle)
      ? `小心反击。大牙命中${shared.name}添2点剧毒，双头蛇可接狂咬吸魔。`
      : `大牙命中${shared.name}可加2点剧毒。若仍在双头蛇范内，狂咬能多吸魔。`);
    return ally ? {...tip, slot:undefined, teamwork:true} : tip;
  }
  if (ally) return null;
  const first = victims.find(canHit);
  if (first) {
    return hint(0, 86, 'attack', '出手顺序', body(first), counterRisk(actor, first, battle)
      ? `${first.name}贴身可能反击。还可普攻${attacks}次，大牙用后就不能普攻了。`
      : `还可普攻${attacks}次。想多打${first.name}，把大牙留到普攻之后。`);
  }
  if (victims.length) {
    return hint(0, 82, 'attack', '大牙目标', victims.flatMap(body), counterRisk(actor, victims[0], battle)
      ? `大牙破魔且无法回避，但贴身打${victims[0].name}仍要小心反击。`
      : `大牙能打到${victims[0].name}，破魔且无法回避。用后本回合不能再普攻。`);
  }
  const slowed = foes.filter(u => snakes(u) && !u.name.includes('毒蛇') && covered(spread?.preview?.cells, u));
  if (slowed.length) {
    return hint(2, 79, 'attack', '沼泽减速', slowed.flatMap(body),
      `${slowed[0].name}有${snakes(slowed[0])}点毒蛇。用毒性扩散铺沼泽，留在里面每点减1速。`);
  }
  if (fang?.uses_this_turn) return hint(0, 59, 'support', '大牙已用', body(actor), '已用大牙，本回合就算再获得普攻次数也不能普攻。');
  return hint(0, 35, 'support', '出手顺序', body(actor), '大牙破魔且不能回避。想保留普攻，就先普攻再用大牙。');
}

function doubleAdvice({actor, foes, action, skill, canHit, attacks}) {
  const bite = skill('double_snake_bite');
  const bites = foes.filter(u => targets(bite, u) && venom(u) && drainable(u));
  if (bites.length) {
    const possible = u => Math.min(venom(u), u.mana);
    const best = bites.reduce((a, b) => possible(b) > possible(a) ? b : a);
    return hint(0, 87, 'attack', '狂咬吸魔', body(best),
      `${best.name}有${venom(best)}点剧毒、剩${best.mana}魔。现在用蛇的狂咬最多吸${possible(best)}魔。`);
  }
  const first = foes.find(u => canHit(u) && drainable(u) && u.mana > venom(u));
  const followUp = action('double_snake_bite');
  if (first && trait(actor, '双头蛇剧毒') && followUp && !followUp.disabled_reason && ready(actor, 'double_snake_bite')) {
    return hint(0, 80, 'attack', '普攻叠毒', body(first),
      `还可普攻${attacks}次。先打${first.name}，每命中一次加1点剧毒，再接狂咬吸魔。`);
  }
  if (venom(actor) && trait(actor, '双头蛇剧毒护身')) {
    return hint(1, 62, 'support', '剧毒护身', body(actor), `自身有${venom(actor)}点剧毒，扣血前可花1点挡掉这次伤害。`);
  }
  return null;
}

export function venomAdvice({actor, subject, battle, actions, enemy}) {
  if (!hero(actor) || !hero(subject) || actor.player_id == null || !battle
      || battle.pending_chain || battle.pending_damage_choice || battle.pending_respawn || battle.winner) return null;
  if (enemy) return subject.player_id !== actor.player_id ? threat(actor, subject, battle) : null;
  if (!/^excel_r28[2-6]$/.test(actor.hero_code) || !actions?.actions?.length
      || (actor.id !== subject.id && actor.hero_code !== 'excel_r284')) return null;
  const units = (battle.units ?? []).filter(visible);
  const foes = units.filter(u => u.player_id != null && u.player_id !== actor.player_id
    && !u.cannot_be_targeted && !u.mounted_on_unit_id);
  const action = code => actions.actions.find(a => a.code === code);
  const skill = code => !actor.cannot_use_skills && !status(actor, '心眼封锁')
    && actions.actions.find(a => a.code === code && a.available);
  const attacks = actions.attacks_left;
  const canHit = u => attacks > 0 && !actor.cannot_attack && action('attack')?.available && targets(action('attack'), u)
    && !u.physical_immunity && !(actor.performed_active_skill && trait(u, '技能后免伤'))
    && !(status(actor, '致盲') && actor.mana < 1);
  const context = {actor, subject, units, foes, action, skill, canHit, attacks, battle};
  switch (actor.hero_code) {
    case 'excel_r284': return pythonAdvice(context);
    case 'excel_r283': return doubleAdvice(context);
    case 'excel_r282': {
      const fang = skill('snake_fang');
      // Unlike 大牙, 毒蛇之牙 explicitly ignores magic immunity.
      const target = foes.find(u => targets(fang, u) && !status(u, '终结') && !u.name.includes('毒蛇')
        && u.stats?.defense > 1 && near(actor, u, 3));
      if (target && trait(actor, '毒蛇王守备压制')) {
        return hint(1, 81, 'attack', '毒蛇之牙', body(target),
          `${target.name}在压制范围内。用毒蛇之牙加1点毒蛇，可让它少1守。`);
      }
      if (targets(fang, actor) && trait(actor, '毒蛇点数连击') && !actor.cannot_attack) {
        return hint(0, 76, 'support', '毒蛇之牙', body(actor),
          '毒蛇之牙可以选自己。给自己加1点毒蛇，就能多普攻1次。');
      }
      break;
    }
    case 'excel_r285': {
      const spray = skill('venom_spray');
      if (action('venom_spray')?.uses_this_turn && trait(actor, '毒蛇点数连击') && foes.some(canHit)) {
        return hint(0, 78, 'attack', '额外普攻', foes.filter(canHit).flatMap(body),
          `自己和相邻单位的毒蛇点都算连击。现在还可普攻${attacks}次。`);
      }
      const shape = spray?.preview?.selection?.patterns?.find(cells => covered(cells, actor));
      if (shape && targets(spray, actor) && trait(actor, '毒蛇点数连击') && !actor.cannot_attack) {
        return hint(0, 76, 'support', '毒液喷射', body(actor),
          '喷射时把自己也圈进去。自己和相邻单位每新增1点毒蛇，就多1次普攻。');
      }
      break;
    }
    case 'excel_r286': {
      const disease = skill('black_snake_disease');
      const affected = foes.filter(u => targets(disease, u) && snakes(u) && vulnerable(u));
      if (snakes(actor) && affected.length) {
        return hint(1, 84, 'attack', '黑蛇病', affected.flatMap(body),
          `我有${snakes(actor)}点毒蛇，花1点放黑蛇病。对${affected[0].name}按攻${snakes(affected[0])}结算。`);
      }
      if (snakes(actor) && trait(actor, '蛇点保命')) {
        return hint(0, 60, 'support', '留点挡伤', body(actor),
          `我有${snakes(actor)}点毒蛇。留1点能挡一次伤害，攒到3点能召大蛇。`);
      }
    }
  }
  return null;
}
