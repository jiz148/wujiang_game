// These links use only the viewer's public units and the current action previews.
import { planMove } from '../move-routes.js';
import { body, closestStops, distance, near, status, targets, trait } from './team-geometry.js';

const attachmentStatus = (unit, name) => unit.statuses?.find(s => s.name === name);
const summoned = unit => unit.is_summon || unit.is_clone;
const label = unit => unit.is_clone ? `${unit.name}的分身` :
  unit.name?.includes('骷髅飞盗团') ? unit.name.split('。').at(-1) : unit.name;
const nearCell = (point, unit, radius = 1) => body(unit).some(p => distance(p, point) <= radius);
const overlaps = (cells, unit) => cells?.some(p => nearCell(p, unit, 0));
const shifted = (unit, anchor) => body(unit).map(p => ({
  x:p.x + anchor.x - unit.position.x, y:p.y + anchor.y - unit.position.y
}));
const hint = (priority, tone, caption, cells, text) => ({priority, tone, caption, cells, text});
const active = (battle, unit) => battle.active_units?.some(e => e.unit_id === unit.id);
const shipCode = 'flying_dragon_ship_atlanta';
const crew = {
  excel_r329:'参谋在船上，船每回合多一次普攻。',
  excel_r330:'舵手在船上，船速加2，穿人时按攻4造成伤害。',
  excel_r331:'侦察兵在船上，船每次受伤都有1/3几率免伤。',
  excel_r332:'斗士在船上，船的攻加1。',
  excel_r333:'炮手在船上，船的范加2，普攻改为2×2。'
};

function shipLink({actor, ally, units, skill, special}) {
  const ship = ally.hero_code === shipCode ? ally : ally.mounted_on_unit_id && units.find(u => u.hero_code === shipCode
    && u.id === ally.mounted_on_unit_id && u.player_id === actor.player_id);
  if (!ship) {
    const summon = skill('flying_dragon_ship');
    if (!summon?.preview?.cells?.length || !crew[ally.hero_code] || summoned(ally) || special('真回合制')
        || ally.mounted_on_unit_id || body(ally).length !== 1) return null;
    return hint(67, 'support', '登船准备', body(ally),
      `我方只能有一艘飞龙船，可为${label(ally)}留个登船位。${crew[ally.hero_code]}`);
  }
  const departure = skill('departure_signal');
  if (departure && targets(departure, ship) && departure.preview.cells?.length && !ship.cannot_move) {
    return hint(83, 'move', '启航落点', departure.preview.cells,
      '启航号能让飞龙船载人直行5格，并获得魔免直到我下个回合结束。');
  }
  if (actor.mounted_on_unit_id !== ship.id || special('真男人模式')) return null;
  if (ship.ship_passive_rider_id && ship.ship_passive_rider_id !== actor.id) {
    return hint(92, 'danger', '护船名额', body(ship), '这回合已有其他乘员替飞龙船用过被动技能，我不能再替船连锁。');
  }
  if (ship !== ally && crew[ally.hero_code]) {
    return hint(37, 'support', '同船协作', body(ally),
      `${crew[ally.hero_code]}每回合只有一名乘员能对船用被动技能。`);
  }
  return hint(31, 'support', '同船协作', body(ship),
    `${crew[actor.hero_code] ?? ''}每回合只有一名乘员能对飞龙船用被动技能。`);
}

function ridingBenefit(rider, mount) {
  if (mount.hero_code === shipCode) return crew[rider.hero_code] ?? '飞龙船能同时载人，每回合仅一名乘员能对船用被动技能。';
  if (trait(mount, '魔人骑乘') && rider.role === '法师' && body(rider).length === 1) {
    return '乘骑后，法师可选魔人作为技能来源。';
  }
  if (trait(rider, '龙血乘骑') && !summoned(mount) && ['古龙', '飞龙'].includes(mount.race)) {
    return '乘骑期间，龙全能力加1并获得自然回复。';
  }
  if (!mount.is_mount) return null;
  if (trait(mount, '巨盾战马可乘骑')) return '战马受到的近战伤害减1、远程减2，破魔和半破魔除外。';
  if (trait(mount, '魔导兽乘骑')) return '魔导兽普攻吸来的魔归召唤者。';
  return '坐骑通常替骑手承受攻击和技能，骑手仍可替坐骑连锁。';
}

function boarding({actor, ally, available, actions, special, shared}) {
  if (actor.mounted_on_unit_id === ally.id || ally.mounted_on_unit_id === actor.id) {
    const rider = actor.mounted_on_unit_id === ally.id ? actor : ally;
    const mount = rider === actor ? ally : actor;
    if (mount.hero_code === shipCode || mount.is_mount) return null;
    const source = available.find(a => a.effect_source_options?.some(u => u.unit_id === mount.id)
      && (!a.preview?.requires_target || a.preview.cells?.length || a.preview.target_unit_ids?.length));
    if (source && rider === actor) return hint(77, 'support', '借身施法', body(mount),
      `这次用${source.name}，我可以选择${mount.name}作为技能来源。`);
    if (special('老一套对我没用') && trait(rider, '龙血乘骑')) return null;
    const benefit = ridingBenefit(rider, mount);
    return benefit && hint(36, 'support', '乘骑配合', body(ally), benefit);
  }
  if (actions?.can_move === false || special('真回合制') || special('不是，这怎么有根铁链?')) return null;
  const pickingUp = !ally.mounted_on_unit_id && !ally.is_mount && ridingBenefit(ally, actor);
  const mount = pickingUp ? actor : ally;
  const rider = pickingUp ? ally : actor;
  let benefit = pickingUp || ridingBenefit(rider, mount);
  if (!benefit || rider.is_mount || actor.cannot_move || actor.cannot_normal_move
      || rider.standable_terrain || mount.standable_terrain
      || (!mount.allows_multiple_riders && mount.ridden_by_unit_id)
      || (status(actor, '致盲') && actor.mana < 1)) return null;
  if (special('老一套对我没用') || special('真男人模式') || special('来把快速')) {
    benefit = '坐骑通常替骑手承受攻击和技能。';
  }
  const move = available.find(a => a.kind === 'move')?.preview;
  if (move?.selection?.mode !== 'move_path' || !move.selection.step_costs || !move.cells?.length) return null;
  // The engine supplies legal final anchors, including occupied seats. Transit
  // squares never suffice, and the rider's entire footprint must fit on board.
  const covers = anchor => pickingUp
    ? body(rider).every(p => shifted(mount, anchor).some(q => !distance(p, q)))
    : shifted(rider, anchor).every(p => nearCell(p, mount, 0));
  const candidates = move.cells.filter(covers);
  if (!candidates.length) return null;
  const plan = shared.mountPlan ??= planMove(move, actor.position, []);
  const cells = [...plan.steps, ...plan.routes.values()]
    .filter(n => n.canStop && candidates.some(p => !distance(p, n.anchor))).map(n => n.anchor);
  if (!cells.length) return null;
  const text = pickingUp ? `我移到标出的落点就能载上${label(ally)}。`
    : `普通移动停在标出的格子，就能${actor.mounted_on_unit_id ? '换乘' : '乘上'}${label(ally)}。`;
  return hint(82, 'move', '乘骑落点', cells, text + benefit);
}

function waltz({actor, ally, units, skill, special}) {
  const move = skill('battle_waltz')?.preview;
  if (!move?.cells?.length || ally.cannot_be_targeted || ally.is_clone || special('来把快速')
      || special('不是，这怎么有根铁链?') || special('真回合制')
      || ally.id === actor.mounted_on_unit_id || ally.mounted_on_unit_id === actor.mounted_on_unit_id
      || status(ally, `战场华尔兹·${actor.id}`)) return null;
  const mount = units.find(u => u.id === actor.mounted_on_unit_id && u.player_id === actor.player_id);
  if (!mount || mount.cannot_move) return null;
  const cells = move.cells.filter(p => {
    const landing = shifted(mount, p);
    return !overlaps(landing, ally) && landing.some(q => nearCell(q, ally));
  });
  if (!cells.length) return null;
  return hint(78, 'move', '华尔兹落点', cells,
    `战场华尔兹落在这里，${label(ally)}就在坐骑旁，可获得速加2，持续到其下回合结束。`);
}

const puppetBenefits = {
  '诅咒之颜装备':'守、速各加1，受普攻时还能按攻2反伤。',
  '印第安娃娃装备':'每回合多一次普攻。其他单位对其用技能后，本回合不能再用主动技能。',
  '魅惑裙摆装备':'速、范各加1。其回合结束时会伤及身边的队友，记得散开。'
};

function attachment({actor, ally, available, skill, cast}) {
  const attached = attachmentStatus(ally, '埃德附体');
  if (attached?.host_id === actor.id && status(actor, '埃德附体宿主')) {
    const paid = available.find(a => a.kind === 'skill' && a.timing === 'active' && a.mana_cost > 0);
    if (paid) return hint(96, 'danger', '附体代价', body(actor),
      `埃德正附在我身上。用${paid.name}若要付魔，有一半几率免魔，但我当前血量也会减半。`);
  }
  if (attachmentStatus(actor, '埃德附体')?.host_id === ally.id && skill('ed_detach')?.preview?.cells?.length) {
    return hint(73, 'move', '解除附体', skill('ed_detach').preview.cells,
      `解除附体后我还能行动，${label(ally)}再用费魔主动技能就不用冒半血风险了。`);
  }
  if (attachmentStatus(ally, '代行契约附着')?.carrier_id === actor.id) {
    return hint(36, 'support', '契约同行', body(actor), '暮别会随我移动。带他贴近敌人，方便他解除契约时伤害并吸魔。');
  }
  const agency = skill('agency_contract')?.preview;
  if (agency?.selection?.attached && attachmentStatus(actor, '代行契约附着')?.carrier_id === ally.id && agency.cells?.length) {
    return hint(72, 'attack', '解约范围', agency.cells,
      `解除契约能让我守加4，还能伤害${label(ally)}周围的敌人并吸魔。`);
  }
  if (ally.is_clone || ally.cannot_be_targeted || ally.occupied_cells?.length === 0) return null;
  const friend = label(ally);
  if (cast('ed_possess') && ally.skills?.some(a => a.timing === 'active' && a.mana_cost > 0)) {
    return hint(79, 'support', '附体代价', body(ally),
      `我附体后，${friend}用费魔主动技能有一半几率免魔并损失一半现血，我的攻守速各加1。`);
  }
  if (cast('agency_contract') && agency.selection?.targets?.some(t => t.unit_id === ally.id && t.skills?.length)) {
    const statNames = {attack:'攻', defense:'守', speed:'速', attack_range:'范', mana:'魔上限'};
    const stat = agency.selection.stats?.filter(k => statNames[k] && ally.stats?.[k] > actor.stats?.[k])
      .sort((a, b) => (ally.stats[b] - actor.stats[b]) - (ally.stats[a] - actor.stats[a]))[0];
    return hint(77, 'support', '代行契约', body(ally), stat ?
      `代行契约可借${friend}的${statNames[stat]}，从${actor.stats[stat]}升到${ally.stats[stat]}，还能借一个技能。` :
      `我可以附在${friend}身上随行，借一项当前能力和一个技能。施法费用由我承担。`);
  }
  if (cast('puppet_equip')) {
    const bonus = puppetBenefits[actor.traits?.find(t => puppetBenefits[t.name])?.name];
    if (bonus) return hint(78, 'support', '傀儡装备', body(ally), `装备到${friend}身上能让其${bonus}`);
  }
  if (cast('butterfly_equip')) return hint(77, 'support', '短剑装备', body(ally),
    `我可以化成短剑，让${friend}攻加1，每回合还能用一次振翅直线飞行3格。`);
  if (cast('electronic_fusion')) return hint(78, 'support', '电子融合', body(ally),
    `融合后${friend}能飞行，攻守范各加1。若宿主被破坏，我也会被破坏。`);
  if (cast('demon_contract') && !status(ally, '恶魔契约')) {
    return hint(74, 'support', '恶魔契约', body(ally),
      `与${friend}签约后，双方攻守各加1，但每人每回合只能用一次主动技能。`);
  }
  return null;
}

// A shared action code can identify different skills. Check the actual
// selection data as well as the public name (实验 vs 实验体).
function imitations({ally, skill, cast}) {
  const experiment = skill('experiment');
  const friend = label(ally);
  if (experiment?.name === '实验' && cast('experiment') && !status(ally, '实验倒计时')) {
    return hint(92, 'danger', '实验代价', body(ally),
      `实验会让${friend}全能力加2，但过完自己的3个回合就会死亡。`);
  }
  if (experiment?.name === '实验体') {
    const template = experiment.preview?.selection?.candidates?.find(t => t.id === ally.id);
    if (template?.cells?.length) return hint(75, 'support', '实验体落点', template.cells,
      `用${friend}作模板，实验体能保留原始能力和特性，不能施放技能，3轮后破坏。`);
  }
  if (cast('thought_sketch')?.preview?.destinations_by_target?.[ally.id]?.length) {
    return hint(76, 'support', '镜像行动', body(ally),
      `思想速写能复制${friend}当前状态，让镜像立即普攻或使用一次可用技能，随后破坏。`);
  }
  const trick = cast('clever_trick')?.preview?.selection?.choices?.find(c => c.code === ally.id);
  if (trick?.patterns?.some(pair => pair.length === 2)) return hint(74, 'support', '分身模板', body(ally),
    `灵巧把戏可在${friend}周围5×5内造两个分身。两个都破坏后才能再用。`);
  return null;
}

const hellRebirth = ['地狱再临', '军神再临', '赤候牺牲', '地狱骑士再临', '地狱刺客再临',
  '地狱猎人救援', '武神再临', '地狱犬群再临'];

function sacrifices({actor, ally, cast, special}) {
  const friend = label(ally);
  const fusion = cast('ancient_fusion')?.preview?.selection;
  const death = cast('hell_shuffle') || cast('hell_feast');
  const resentment = cast('hell_resentment');
  if (fusion || (!summoned(ally) && (death || resentment))) {
    if (special('骤死模式')) return hint(98, 'danger', '骤死风险', body(ally),
      `${fusion ? '古代融合' : (death || resentment).name}若破坏我方武将，骤死模式下我方立即落败。`);
    if (special('软柿子')) return hint(95, 'danger', '替死风险', body(ally),
      '软柿子模式下，牺牲武将可能由顺位中的下一名队友替死。先核对行动顺序。');
  }
  if (fusion?.targets?.some(t => t.unit_id === ally.id) && fusion.skills?.length) {
    const skill = fusion.skills.find(s => !ally.skills?.some(t => s.code === t.code));
    return hint(91, 'danger', '古代融合', body(ally), `古代融合会破坏我，让${friend}永久攻守速各加1。`
      + (skill ? `可传给它尚未掌握的${skill.name}。` : '重复技能不会再加一份。'));
  }
  if (cast('brutal_policy')?.preview?.selection?.targets?.some(t => t.unit_id === ally.id && t.skills?.length)) {
    return hint(90, 'danger', '夺技代价', body(ally),
      `残暴政策每从${friend}拿走一个技能，我得到1魔力点，但它本场都不能再用这个技能。`);
  }
  if (cast('demon_link') && !ally.is_clone) return hint(91, 'danger', '链接代价', body(ally),
    `恶魔链接也能选中${friend}。命中后我会吸走队友的攻和速，选目标时避开它。`);
  if (ally.total_shields > 0) return null;
  if (death && !summoned(ally) && hellRebirth.some(name => trait(ally, name))) {
    return hint(76, 'support', '破坏后回场', body(ally),
      `${death.name}若破坏${friend}，它能在下个敌方武将回合结束时以0魔回场。留意这段空档。`);
  }
  if (resentment && !ally.is_clone && trait(actor, '友军献祭成长')) {
    return hint(91, 'danger', '迁怒代价', body(ally),
      `迁怒命中会直接破坏${friend}，魔免也挡不住。`
      + (trait(ally, '守护灵范围') ? '守护灵破坏还会带走召唤者。' : ''));
  }
  return null;
}

// A copy code identifies what the copy shares with its original. The snapshot
// does not publish a generic summoner ID, so never infer kinship by name alone.
const copies = {
  shadow_copy:'暗刺复制体和本体共用魔。用隐身还能让己方同名武将一起隐身。',
  dragon_rider_copy:'分裂出的龙骑独立用魔。同一回合追击同名友军普攻过的目标能破魔。',
  yokai_replica:'秘术。化的复制体与本体共用魔和每回合技能次数，先安排好由谁出手。',
  corpse_knight_copy:'腐烂之宴的复制体与本体共用魔，别把两边显示的魔加起来算。',
  hisoka_mirage:'马戏幻影和本体共用魔。3轮后若两者都在场，还要选一个破坏。',
  seahorse_copy_unit:'海马骑士的两具复制体与本体共用魔。先给后续行动留魔。',
  leopard_beast_copy:'兽性分离的复制体当轮就能行动，和本体共用魔。',
  mipa_copy:'米帕的复制体与本体共用魔。全队米帕每回合合计只能复制一次。',
  puppet_twelve_copy:'同源傀儡共用魔。己方同名单位被破坏时，我能拿到傀儡计数点。'
};

function copyLink({actor, ally, skill, stops}) {
  if (actor.name !== ally.name || ally.is_clone) return null;
  if (trait(actor, '米帕相连之守') && trait(ally, '米帕相连之守')) {
    if (near(actor, ally, 1)) return hint(38, 'support', '相邻合守', body(ally),
      '我和这名米帕相连，按攻守结算的伤害可以合守。全队每回合共用一次复制。');
    const bridge = skill('mipa_clone')?.preview?.cells?.filter(p => nearCell(p, ally) && nearCell(p, actor));
    if (bridge?.length) return hint(83, 'support', '复制落点', bridge,
      '把米帕复制在中间，三人就能连起来合守。全队每回合只可复制一次。');
    const steps = closestStops(stops, p => nearCell(p, ally));
    if (steps.length) return hint(62, 'move', '相邻合守', steps, '走到另一名米帕旁边，按攻守计算伤害时能把守加起来。');
  }
  if (trait(actor, '龙骑追击') && trait(ally, '龙骑追击') && !summoned(ally)) {
    return hint(32, 'support', '追击破魔', body(ally), '同一回合内，我普攻另一名龙骑或其召唤物打过的目标能破魔。');
  }
  const note = ally.is_summon && copies[ally.hero_code];
  return note ? hint(35, 'support', '复制配合', body(ally), note) : null;
}

function friendlyFire({actor, ally, skill, cast, units, available}) {
  if (ally.mounted_on_unit_id || ally.cannot_be_targeted) return null;
  const immune = unit => trait(unit, '己方伤害免疫') || trait(unit, '水银免友伤');
  if (status(actor, '魅惑裙摆装备') && !immune(ally) && near(actor, ally, 1) && !near(actor, ally, 0)) {
    return hint(95, 'danger', '裙摆误伤', body(ally),
      `我回合结束时，魅惑裙摆会波及${label(ally)}。结束前尽量分开。`);
  }
  if (trait(ally, '红龙炎域') && !actor.mounted_on_unit_id && !actor.magic_immunity && !immune(actor)
      && near(actor, ally, 3) && !near(actor, ally, 0)) {
    return hint(93, 'danger', '炎域误伤', body(ally),
      '红龙在召唤者回合开始和结束时都会伤及友军。我需要与龙身每一格都隔开至少4格。');
  }
  if (trait(actor, '骑士开场坐骑') && !ally.magic_immunity && !immune(ally)) {
    const dragon = units.find(u => u.mount_owner_id === actor.id && trait(u, '红龙炎域')
      && u.alive && !u.banished && u.position && u.player_id === actor.player_id);
    if (dragon && near(ally, dragon, 3) && !near(ally, dragon, 0)) {
      return hint(94, 'danger', '炎域误伤', body(ally),
        `我回合结束时红龙炎域会波及${label(ally)}。结束前留意龙身周围3格。`);
    }
  }
  if (status(ally, '印第安娃娃装备') && !status(actor, '印第安娃娃禁主动')
      && available.some(a => a.kind === 'skill' && a.timing === 'active' && targets(a, ally))) {
    return hint(93, 'danger', '娃娃封技', body(ally),
      `${label(ally)}装备了印第安娃娃。我对其用技能后，本回合不能再用主动技能，先做其他事。`);
  }
  if (ally.is_clone && !trait(ally, '游侠分身抗术')) {
    const dissolve = ['defend_twice', 'baptism', 'heal', 'fried_inspire', 'demon_link', 'experiment']
      .map(cast).find(a => a && a.name !== '实验体');
    if (dissolve) return hint(95, 'danger', '分身消散', body(ally),
      `这是我方${label(ally)}。${dissolve.name}若对它生效，分身会消散，选目标前先看清本体。`);
  }
  if (ally.magic_immunity || status(ally, '烈火罩') || status(ally, '终结')
      || trait(ally, '世界之种技能效果免疫') || trait(ally, '亚历山大技能效果免疫')) return null;
  const fragile = summoned(ally);
  if (!fragile && !status(ally, '隐身')) return null;
  const consequence = fragile ? `可能破坏我方${label(ally)}` : `可能让${label(ally)}失去隐身`;
  const tether = trait(ally, '守护灵范围') ? '守护灵破坏还会带走召唤者。' : '';
  if (overlaps(skill('natsume_dispel')?.preview?.cells, ally) && !(ally.total_shields > 0 || ally.dodge_charges > 0)) {
    return hint(96, 'danger', '驱散风险', body(ally), `驱散也会影响友军，${consequence}。${tether}`);
  }
  const gale = skill('gale')?.preview;
  const directions = gale?.selection?.choices?.filter(c => gale.pattern_destinations?.some(d =>
    d.choice_code === c.code && overlaps(d.destination_cells, ally)));
  if (directions?.length) return hint(94, 'danger', '狂风风险', body(ally),
    `${directions.map(c => c.label).join('或')}吹狂风，${consequence}。${tether}`);
  if (fragile && (ally.is_clone || copies[ally.hero_code]) && cast('interference') && !(ally.total_shields > 0)) {
    return hint(93, 'danger', '干扰风险', body(ally),
      `干扰不分敌我，有效命中也会破坏我方${ally.is_clone ? '分身' : '复制体'}。选区避开${label(ally)}。`);
  }
  return null;
}

function summonPlan({ally, skill, special}) {
  if (summoned(ally) || ally.mounted_on_unit_id || ally.cannot_be_targeted || special('真回合制')) return null;
  const placements = code => skill(code)?.preview?.cells?.filter(p => nearCell(p, ally));
  if (ally.role === '法师' && !status(ally, '法师斗篷')) {
    const cloak = placements('summon_mage_cloak');
    if (cloak?.length && !special('来把快速')) return hint(79, 'support', '斗篷落点', cloak,
      `把法师斗篷召到${label(ally)}身边，当轮就能操作斗篷。装备后可飞行，速加3、守加1，多一次移动。`);
  }
  if (ally.role === '剑士') {
    const guard = placements('forge_avalon');
    const attack = placements('forge_gallban');
    if (guard?.length && (!attack?.length || ally.hp < ally.max_hp) && !special('老一套对我没用')) {
      return hint(65, 'support', '圣剑落点', guard,
        `把阿瓦隆召在${label(ally)}身边。等剑能行动后再装备，守加2，每次本人回合开始回血1/4。`);
    }
    if (attack?.length) return hint(65, 'support', '圣剑落点', attack,
      `把伽勒班召在${label(ally)}身边。等剑能行动后装备，攻减1，每回合多两次普攻和两次移动。`);
  }
  if (['火', '炎'].includes(ally.attribute)) {
    const chimera = placements('chimera');
    if (chimera?.length) return hint(77, 'support', '奇美拉落点', chimera,
      `让奇美拉紧邻${label(ally)}，可把它的攻提高1。注意旁边的水属性队友会减攻。`);
  }
  return null;
}

function summonSupport({actor, ally, cast, battle, stops, special}) {
  if (!summoned(ally)) return null;
  const inRange = radius => near(actor, ally, radius);
  const moveInto = (radius, text, caption) => {
    const cells = closestStops(stops, p => nearCell(p, ally, radius));
    return cells.length ? hint(60, 'move', caption, cells, text) : null;
  };
  if (trait(actor, '弗里德统帅') && !ally.is_clone) {
    if (!inRange(1)) return moveInto(1, `贴近${label(ally)}，统帅能分享我的常驻特性和正向能力加成。`, '统帅范围');
    if (cast('fried_inspire') && active(battle, ally) && ally.turn_ready && !status(ally, '鼓舞')
        && !ally.cannot_move && !ally.cannot_normal_move && !special('来把快速') && !special('真回合制')) {
      return hint(78, 'support', '鼓舞行军', body(ally),
        `对${label(ally)}用鼓舞，本回合速翻倍、移动次数加1。离开我身边会失去统帅加成。`);
    }
    return hint(34, 'support', '统帅范围', body(ally), `${label(ally)}紧邻我，能共享常驻特性和正向能力加成。`);
  }
  if (trait(ally, '守护灵范围') && trait(actor, '守护灵牵系') && active(battle, ally)
      && actor.skills?.some(s => s.code === 'summon_' + ally.hero_code)) {
    const unsafe = stops().filter(n => distance(n.anchor, ally.position) > 6).map(n => n.anchor);
    if (unsafe.length) return hint(98, 'danger', '牵系断裂', unsafe,
      `别停在标出的格子。与${ally.name}相距超过6格会让我们一起破坏。`);
    return hint(38, 'support', '牵系距离', body(ally),
      `我和${ally.name}相距${distance(actor.position, ally.position)}格。距离不能超过6格，守护灵被破坏也会带走我。`);
  }
  if (trait(ally, '浮游炮干扰源') && inRange(3) && !special('真男人模式')
      && actor.skills?.some(s => ['passive', 'reaction'].includes(s.timing))) {
    return hint(91, 'danger', '浮游炮干扰', body(ally), '我也在暗浮游炮的干扰范围内，被动技能多费1魔。多门炮不会重复加费。');
  }
  if (trait(ally, '奇美拉元素光环')) {
    if (inRange(1) && actor.attribute === '水') return hint(90, 'danger', '奇美拉减攻', body(ally),
      '我是水属性，紧邻我方奇美拉也会减1攻，最低到1。出手前尽量分开。');
    if (['火', '炎'].includes(actor.attribute)) return inRange(1)
      ? hint(37, 'support', '奇美拉增攻', body(ally), '我紧邻奇美拉，攻加1。离开它身边就会失去加成。')
      : moveInto(1, '走到奇美拉旁边，我的攻能加1。', '奇美拉增攻');
  }
  if (cast('cemetery_song') && active(battle, ally) && ally.turn_ready && !special('来把快速')) {
    return hint(77, 'support', '灭亡歌', body(ally),
      `开局唱灭亡歌，${label(ally)}本轮速加2、范加1，代价是我不能移动或普攻。`);
  }
  if (special('老一套对我没用')) return null;
  const manaGap = actor.mana < actor.max_mana && !battle.field_effects?.some(f =>
    f.active !== false && f.name === '光与暗之龙：暗态禁回魔');
  if (trait(ally, '石像鬼供魔') && manaGap && battle.active_turn_unit_id === actor.id) {
    return inRange(1) ? hint(71, 'support', '石像鬼供魔', body(ally), '我若留在石像鬼旁边结束回合，能回1魔。')
      : moveInto(1, '停在石像鬼旁边结束回合，我能回1魔。', '石像鬼供魔');
  }
  if (trait(ally, '地正补给') && !actor.mounted_on_unit_id && (manaGap || (!actor.cannot_heal && actor.hp < actor.max_hp))) {
    const text = `留在地正守护灵周围5×5内，我下回合开始能${manaGap ? '回1魔' : '回血1/4'}。`;
    return inRange(2) ? hint(38, 'support', '地正补给', body(ally), text) : moveInto(2, text, '地正补给');
  }
  return null;
}

const links = [friendlyFire, sacrifices, attachment, imitations, shipLink, boarding, waltz,
  copyLink, summonPlan, summonSupport];

export function linkAdvice(ctx) {
  const {actor, ally, available} = ctx;
  if (actor.id === ally.id || actor.player_id !== ally.player_id || ally.alive === false
      || !ally.position || ally.banished || ally.destroyed || ally.is_army_soldier) return null;
  const skill = code => !actor.cannot_use_skills && available.find(a => a.kind === 'skill' && a.code === code);
  const cast = code => {
    const action = skill(code);
    return action && targets(action, ally) && !ally.cannot_be_targeted ? action : null;
  };
  const pair = {special:() => false, stops:() => [], shared:{}, ...ctx, skill, cast};
  if (ally.occupied_cells?.length === 0 || actor.occupied_cells?.length === 0) return attachment(pair);
  let best = null;
  for (const link of links) {
    const cue = link(pair);
    if (cue && (!best || cue.priority > best.priority)) best = cue;
  }
  return best;
}
