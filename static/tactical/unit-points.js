// Shared read-only presentation. A point may be banked on the hero or
// represented by several effects with different casters and expiry times.
import { trimNumber } from './vfx.js';

export function visibleEffects(unit) {
  const rows = unit.status_effects || (unit.statuses || []).map(s => typeof s === 'string' ? {name:s} : s);
  const points = unit.mana_points ?? unit.stats?.mana_points;
  // Older BP snapshots record the balance but not its origin or capacity.
  if (points > 0 && !rows.some(row => row.counter?.name === '魔力点')) {
    return [...rows, {name:'魔力点', counter:{name:'魔力点', short:'魔点', value:points}}];
  }
  return rows;
}

export function pointTotals(effects) {
  const totals = new Map();
  for (const {counter} of effects) {
    if (!counter || !Number.isFinite(counter.value)) continue;
    const prior = totals.get(counter.name);
    if (!prior) totals.set(counter.name, {...counter, sources:1});
    else {
      prior.value += counter.value;
      prior.sources++;
      // A cap can be per caster. Two 2-point marks are not a single 4/2.
      delete prior.limit;
    }
  }
  return [...totals.values()];
}

export function pointTone(point) {
  return point.name === '魔力点' ? 'mana-point' : 'counter';
}

export function pointValue(point) {
  return trimNumber(point.value) + (point.limit > 0 ? ' / ' + trimNumber(point.limit) : '');
}

export function pointStrip(points, inspectId) {
  const strip = document.createElement('div');
  strip.className = 'point-strip';
  for (const point of points) {
    const item = document.createElement(inspectId ? 'button' : 'span');
    item.className = 'point-balance tone-' + pointTone(point);
    if (inspectId) {
      item.type = 'button';
      item.dataset.inspectStatus = inspectId;
      item.dataset.inspectCounter = point.name;
      item.setAttribute('aria-label', point.name + ' ' + pointValue(point) + '，查看来源与用途');
    }
    const label = document.createElement('span');
    label.textContent = point.name;
    const number = document.createElement('b');
    number.textContent = (point.sources > 1 ? '合计 ' : '') + pointValue(point);
    item.append(label, number);
    if (point.limit > 0) {
      const bar = document.createElement('i');
      bar.setAttribute('aria-hidden', 'true');
      bar.style.width = Math.max(0, Math.min(100, 100 * point.value / point.limit)) + '%';
      item.append(bar);
    }
    strip.append(item);
  }
  return strip;
}
