import { pointTotals, visibleEffects } from './unit-points.js';

function statusBalances(unit) {
  const rows = visibleEffects(unit);
  const balances = new Map();
  for (const point of pointTotals(rows)) {
    balances.set(point.name, {label:point.short || point.name, value:point.value, point:true});
  }
  for (const row of rows) {
    if (row.counter || !row.name || row.name === '魔力点') continue;
    const prior = balances.get(row.name);
    const bank = row.flags?.find(flag => flag === 'total_shields' || flag === 'dodge_charges');
    const value = bank && Number.isFinite(unit[bank]) ? unit[bank] : (prior?.value || 0) + (row.count || 1);
    balances.set(row.name, {label:row.name, value});
  }
  return balances;
}

function attackChange(before, after, prior, unit) {
  const change = unit.attacks_per_turn - prior.attacks_per_turn;
  const sameTurn = before.turn_number === after.turn_number
    && before.active_turn_unit_id === unit.id && after.active_turn_unit_id === unit.id;
  if (!Number.isFinite(change) || !change) {
    return sameTurn && unit.attacks_used === 0 && prior.attacks_used > 0 ? '普攻次数重置' : '';
  }
  const sources = frame => frame.active_units?.find(entry => entry.unit_id === unit.id)?.actions?.attack_sources || [];
  const delta = new Map();
  for (const source of sources(before)) delta.set(source.name, (delta.get(source.name) || 0) - source.delta);
  for (const source of sources(after)) delta.set(source.name, (delta.get(source.name) || 0) + source.delta);
  const changed = [...delta].filter(entry => entry[1]);
  const source = changed.length === 1 && changed[0][1] === change ? changed[0][0] : '';
  return '普攻次数 ' + (change > 0 ? '+' : '') + change + (source ? ' · ' + source : '');
}

// Compare public balances, never instance IDs, expiry ticks or order.
// Merge with an existing damage cue to keep a single readout per unit.
export function withStatusChanges(cues, before, after, delay = 0) {
  const previous = new Map((before.units || []).map(unit => [unit.id, unit]));
  const output = new Map(cues.map(cue => [cue.actorId, cue]));
  for (const unit of after.units || []) {
    const prior = previous.get(unit.id);
    if (!prior?.position || !unit.position || unit.banished || prior.banished || unit.destroyed || unit.alive === false
        || prior.destroyed || prior.alive === false) continue;
    const changes = [];
    const attack = attackChange(before, after, prior, unit);
    const trends = [];
    if (attack) {
      changes.push(attack);
      trends.push('action');
    }
    const old = statusBalances(prior);
    const next = statusBalances(unit);
    for (const key of new Set([...next.keys(), ...old.keys()])) {
      const from = old.get(key)?.value || 0;
      const to = next.get(key)?.value || 0;
      if (from === to) continue;
      const row = next.get(key) || old.get(key);
      if (row.point || Math.max(from, to) > 1) changes.push(row.label + ' ' + from + ' → ' + to);
      else changes.push((to ? '获得 ' : '解除 ') + row.label);
      trends.push(from < to ? 'gain' : 'loss');
    }
    if (!changes.length) continue;
    const cue = output.get(unit.id);
    const limit = cue ? 1 : 2;
    const lines = changes.slice(0, limit);
    if (changes.length > limit) lines[limit - 1] += ' 等' + (changes.length - limit + 1) + '项';
    output.set(unit.id, {...(cue || {actorId:unit.id, actor:unit.name, cell:unit.position, delay}),
      changes:lines, trends:trends.slice(0, limit)});
  }
  return [...output.values()];
}
