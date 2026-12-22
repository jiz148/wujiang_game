// All distances use the visible footprint, not just the top-left anchor.
export const body = u => u.occupied_cells?.length ? u.occupied_cells : [u.position];
export const status = (u, name) => u.statuses?.some(s => s.name === name);
const suppressed = new Set(['暗红一指封特性', '唯我独尊压制', '绝对零度', '电子波纹形态', '宇宙飞龙。星辰', '八龙封印']);
export function traitBlock(u, fields) {
  const effect = u.statuses?.find(s => suppressed.has(s.name));
  if (effect) return effect.name;
  if (status(u, '隐身') && u.traits?.some(t => t.name === '隐身时特性无效')) return '隐身';
  if (u.hero_code !== 'excel_r269' && u.position && fields?.some(f => f.active !== false && f.name === '刀锋无效化'
      && f.cells?.some(p => body(u).some(q => p.x === q.x && p.y === q.y)))) return '刀锋无效化';
  return null;
}
export const trait = (u, name, fields) => u.traits?.some(t => t.name === name) && !traitBlock(u, fields);
export const targets = (action, u) => action?.preview?.target_unit_ids?.includes(u.id);
export const distance = (a, b) => Math.max(Math.abs(a.x - b.x), Math.abs(a.y - b.y));
export const aligned = (a, b) => a.x === b.x || a.y === b.y || Math.abs(a.x - b.x) === Math.abs(a.y - b.y);
export const near = (a, b, radius) => body(a).some(p => body(b).some(q => distance(p, q) <= radius));

// Close-range risk only. The chain window and final damage are resolved by the game.
export function counterRisk(actor, target, battle) {
  return trait(target, '可格挡反击', battle.field_effects) && !target.cannot_attack
    && !actor.cannot_be_targeted && !(status(actor, '隐身') && !actor.stealth_revealed)
    && target.stats?.attack_range >= 1 && near(actor, target, 1) && !near(actor, target, 0)
    && !battle.field_effects?.some(f => f.active !== false && f.name?.startsWith('BP特殊模式：') && f.name.includes('真男人模式'));
}

export function closestStops(stops, matches) {
  let min = Infinity;
  const cells = [];
  for (const {anchor, cost} of stops()) {
    if (cost > min || !matches(anchor)) continue;
    if (cost < min) cells.length = 0;
    cells.push(anchor);
    min = cost;
  }
  return cells;
}
