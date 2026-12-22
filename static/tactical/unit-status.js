// The inspector owns its own cursor. Inspecting a status must never stage a battle action.
import { state } from '../core/state.js';
import { positionCombatCues } from './combat-cues.js';
import { bundleFor } from '../core/net.js';
import { actionSkillText } from './action-readability.js';
import { traitReadout } from './trait-text.js';
import { trimNumber } from './vfx.js';
import { battleTeamLabel } from './teams.js';
import { pointStrip, pointTone, pointTotals, pointValue, visibleEffects } from './unit-points.js';

let active = null;

const limits = [
  ['cannot_use_skills', '禁技', '技能'],
  ['active_skill_lock', '封主动', '主动技能'],
  ['cannot_attack', '禁攻', '普攻'],
  ['cannot_move', '禁移', '移动'],
  ['cannot_normal_move', '禁移', '普通移动'],
  ['movement_skill_lock', '禁位', '位移技能'],
  ['cannot_heal', '禁疗', '治疗'],
  ['cannot_evade', '禁闪', '回避'],
];
const guards = [
  ['cannot_be_targeted', '避选'],
  ['magic_immunity', '魔免'],
  ['physical_immunity', '物免'],
  ['total_shields', '盾'],
  ['dodge_charges', '闪'],
];

function badge(effect, unit) {
  if (effect.counter) {
    const point = effect.counter;
    return {tone:pointTone(point), text:point.short + ' ' + trimNumber(point.value), rank:point.value > 0 ? 1 : 4};
  }
  const flags = effect.flags || [];
  // Only credit both immunities to the same effect when it grants both.
  if (flags.includes('magic_immunity') && flags.includes('physical_immunity')) {
    return {tone: 'guard', text: '无敌', rank: 1};
  }
  const limit = limits.find(([key]) => flags.includes(key));
  if (limit) return {tone: 'lock', text: limit[1], rank: 0};
  const guard = guards.find(([key]) => flags.includes(key));
  if (guard) {
    const value = ['total_shields', 'dodge_charges'].includes(guard[0]) ? unit[guard[0]] : null;
    return {tone: 'guard', text: guard[1] + (value > 0 ? value : ''), rank: 1};
  }
  const name = effect.name || '状态';
  if (/中毒|灼烧|燃烧|流血|诅咒|腐蚀/.test(name)) return {tone: 'harm', text: name.slice(0, 2), rank: 1};
  if (name === '近魔防御') return {tone: 'buff', text: '守+' + (effect.count || 1), rank: 2};
  return {tone: 'other', text: name.slice(0, 2), rank: 3};
}

export function publicEffects(unit) {
  return visibleEffects(unit).map(effect => ({
    ...effect, ...badge(effect, unit),
    key: effect.status_id || JSON.stringify([effect.name, effect.source_unit_id, effect.source, effect.duration_text]),
  })).sort((a, b) => a.rank - b.rank);
}

// The board shows the total. The inspector retains each contributor and timer.
function boardMarks(effects, points) {
  if (!points.length) return effects;
  const marks = points.map(counter => {
    const first = effects.find(effect => effect.counter?.name === counter.name);
    return {...first, counter, ...badge({counter})};
  });
  const other = effects.filter(effect => !effect.counter);
  // Keep a critical restriction next to the first balance when space permits.
  if (marks[0].counter.value > 0) {
    return [marks[0], ...other.filter(e => e.rank <= 1), ...marks.slice(1), ...other.filter(e => e.rank > 1)];
  }
  return [...other, ...marks];
}

function el(tag, className, text = '') {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}

function button(className, text, onClick) {
  const node = el('button', className, text);
  node.type = 'button';
  node.addEventListener('click', onClick);
  return node;
}

function effectName(effect) {
  if (effect.counter) return effect.counter.name + ' ' + pointValue(effect.counter);
  return (effect.name || '状态') + (effect.count > 1 ? ' ×' + effect.count : '');
}

function effectChip(effect) {
  return el('span', 'unit-chip-label tone-' + effect.tone, effect.counter ? pointValue(effect.counter) : effect.text);
}

function currentEntry(ctx) {
  return ctx.entries.get(ctx.pin?.id || ctx.peek?.id || state.selectedUnitId)
    || ctx.entries.values().next().value;
}

function closePanel(ctx) {
  ctx.pin = null;
  ctx.peek = null;
  ctx.held = false;
  ctx.resume = null;
  updatePanel(ctx);
}

function inspect(ctx, id, tab = 'status', key = '') {
  const entry = ctx.entries.get(id);
  if (!entry) return;
  ctx.peek = null;
  ctx.held = false;
  ctx.resume = null;
  ctx.pin = {id, tab, key: key || entry.effects[0]?.key};
  updatePanel(ctx);
}

function buildMarkers(ctx, entry) {
  const group = el('div', 'unit-mark-group');
  group.dataset.unitId = entry.unit.id;
  const id = entry.unit.id;
  group.classList.toggle('has-points', entry.points.length > 0);
  for (const effect of entry.marks.slice(0, 2)) {
    const mark = button('unit-mark tone-' + effect.tone, effect.text, () => inspect(ctx, id, 'status', effect.key));
    if (effect.counter) {
      mark.classList.add('is-point');
      const value = trimNumber(effect.counter.value);
      const initial = effect.tone === 'mana-point' ? '点' : effect.counter.short[0];
      mark.dataset.compact = value.length > 2 ? value : initial + value;
    } else mark.dataset.compact = effect.text.slice(0, 2);
    mark.setAttribute('aria-label', entry.unit.name + ' · ' + effectName(effect) + '，查看状态来源');
    const peek = event => {
      if (ctx.held || ctx.pin || event.pointerType === 'touch') return;
      ctx.peek = {id, key: effect.key};
      updatePanel(ctx);
    };
    const leave = () => {
      if (!ctx.peek || ctx.peek.id !== id || ctx.peek.key !== effect.key) return;
      ctx.peek = null;
      updatePanel(ctx);
    };
    mark.addEventListener('pointerenter', peek);
    mark.addEventListener('focus', event => {
      if (mark.matches(':focus-visible')) peek(event);
    });
    mark.addEventListener('pointerleave', leave);
    mark.addEventListener('blur', leave);
    group.append(mark);
  }
  if (entry.marks.length > 1) {
    const more = button('unit-mark is-more', entry.points.length ? '…' : '+' + (entry.marks.length - 1), () => inspect(ctx, id));
    more.classList.toggle('has-extra', entry.marks.length > 2);
    more.setAttribute('aria-label', '查看' + entry.unit.name + '的全部状态');
    group.append(more);
  }
  ctx.layer.append(group);
  return group;
}

function addSource(card, effect, preview) {
  const label = effect.source || [effect.source_unit_name, effect.source_skill].filter(Boolean).join(' · ');
  const row = el('div', 'unit-source');
  row.append(el('span', '', effect.counter?.name === '魔力点' ? '获取途径' : '来源'));
  if (!preview && effect.source_text) {
    const details = el('details', '');
    details.append(el('summary', '', label || effect.name), el('p', 'unit-rule', effect.source_text));
    row.append(details);
  } else {
    row.append(el('strong', '', label || '未记录'));
  }
  if (effect.duration_text) row.append(el('span', 'unit-clock', effect.duration_text));
  card.append(row);
}

function detailView(ctx, entry, selected, preview) {
  const list = el('div', 'unit-effects');
  const effects = preview ? [selected] : entry.effects;
  if (entry.points.length > 1 || entry.points.some(p => p.sources > 1)) {
    list.append(pointStrip(entry.points, preview ? null : entry.unit.id));
  }
  if (!effects.length) list.append(el('p', 'unit-quiet', '当前无附加状态'));
  if (!preview) {
    const restrictions = el('div', 'unit-limits');
    for (const [key, , label] of limits) {
      const effect = effects.find(item => item.flags?.includes(key));
      if (!effect) continue;
      const jump = button('', label + '受限', () => inspect(ctx, entry.unit.id, 'status', effect.key));
      restrictions.append(jump);
    }
    if (restrictions.childElementCount) list.append(restrictions);
  }
  const ordered = selected && !preview ? [selected, ...effects.filter(effect => effect !== selected)] : effects;
  for (const effect of ordered) {
    const focused = selected === effect;
    const card = el('article', 'unit-effect' + (focused ? ' is-current' : ''));
    const heading = el('div', 'unit-effect-title');
    heading.append(effectChip(effect), el('strong', '', effect.counter?.name || effectName(effect)));
    if (!preview && effect.source_unit_id && ctx.entries.has(effect.source_unit_id)) {
      const trace = button('unit-trace', focused ? '已定位' : '定位来源',
        () => inspect(ctx, entry.unit.id, 'status', effect.key));
      trace.setAttribute('aria-pressed', String(focused));
      heading.append(trace);
    }
    card.append(heading);
    if (!effect.counter || effect.source || effect.source_skill || effect.duration_text) addSource(card, effect, preview);
    if (effect.description) card.append(el('p', '', effect.description));
    list.append(card);
  }
  if (preview) list.append(el('small', 'unit-quiet', '点击固定并查看全部状态'));
  return list;
}

function skillView(unit, blocked) {
  const list = el('div', 'unit-effects');
  const hero = (state.heroes || []).find(item => item.code === unit.hero_code);
  for (const skill of unit.skills || []) {
    const card = el('article', 'unit-effect');
    const { original, supplement } = actionSkillText(skill, unit);
    card.append(el('strong', '', skill.name), el('p', '', original || supplement));
    const reason = blocked.find(action => action.code === skill.code)?.disabled_reason;
    if (reason) card.append(el('p', 'unit-blocked', reason));
    if (original && supplement) {
      const note = el('details', 'unit-quiet');
      note.append(el('summary', '', '实战补充'), el('p', '', supplement));
      card.append(note);
    }
    list.append(card);
  }
  const original = unit.raw_skill_text || hero?.raw_skill_text;
  if (!list.childElementCount) list.append(el('p', '', original || '当前无技能资料'));
  const traits = traitReadout(unit, unit.raw_trait_text || hero?.raw_trait_text).rows;
  if (traits.length) list.append(el('strong', 'unit-quiet', '特性'));
  for (const {label, source, description} of traits) {
    const card = el('article', 'unit-effect');
    card.append(el('strong', '', label), el('p', '', source || description || "暂无原文"));
    list.append(card);
  }
  return list;
}

function overview(ctx) {
  const list = el('div', 'unit-overview');
  const units = [...ctx.entries.values()].sort((a, b) => (a.unit.player_id - b.unit.player_id)
    || (a.effects[0]?.rank ?? 4) - (b.effects[0]?.rank ?? 4));
  for (const {unit, effects, marks} of units) {
    const row = button('unit-row', '', () => inspect(ctx, unit.id));
    const heading = el('div', 'unit-row-title');
    const side = ctx.chess ? (unit.player_id === 1 ? '友' : '敌') : battleTeamLabel(unit.player_id);
    heading.append(el('span', 'unit-side side-' + unit.player_id, side), el('strong', '', unit.name));
    if (unit.hp != null) heading.append(el('span', 'unit-quiet', '血 ' + trimNumber(unit.hp) + (unit.mana != null ? '　魔 ' + trimNumber(unit.mana) : '')));
    row.append(heading);
    for (const effect of marks) row.append(el('span', 'unit-chip-label tone-' + effect.tone, effectName(effect)));
    if (!effects.length) row.append(el('small', 'unit-quiet', '无附加状态'));
    list.append(row);
  }
  return list;
}

function readingPosition(ctx) {
  return {
    key: ctx.viewKey,
    scroll: ctx.panel.querySelector('.unit-body')?.scrollTop || 0,
    opened: [...ctx.panel.querySelectorAll('details[open]')].map(d => d.textContent),
  };
}

function updatePanel(ctx) {
  const {panel, pin, peek, held, toggle} = ctx;
  const entry = currentEntry(ctx);
  const open = Boolean(entry && (held || pin || peek));
  panel.hidden = !open;
  ctx.host.classList.toggle('is-reading-status', open);
  toggle?.setAttribute('aria-expanded', String(Boolean(open && !peek)));
  ctx.trace = null;
  if (!open) {
    ctx.signature = '';
    ctx.path.replaceChildren();
    return;
  }
  const tab = held ? 'all' : pin?.tab || 'status';
  const selected = entry.effects.find(effect => effect.key === (pin || peek)?.key) || entry.effects[0];
  const blocked = tab === 'skill' && !ctx.chess
    ? (bundleFor(entry.unit.id)?.actions?.actions || []).filter(action => action.kind === 'skill' && !action.available && action.disabled_reason)
    : [];
  if (tab !== 'all') ctx.trace = {id: entry.unit.id, source: tab === 'status' && selected?.source_unit_id};
  const signature = JSON.stringify([tab, Boolean(peek), selected?.key, entry.unit.id, blocked.map(a => [a.code, a.disabled_reason]),
    tab === 'all' ? [...ctx.entries.values()].map(({unit, effects}) => [unit.id, unit.hp, unit.mana, effects]) :
      tab === 'status' ? entry.effects : entry.unit.skills]);
  if (signature !== ctx.signature) {
    const saved = !held && ctx.resume || readingPosition(ctx);
    const key = JSON.stringify([tab, entry.unit.id, Boolean(peek), selected?.key]);
    ctx.signature = signature;
    ctx.viewKey = key;
    panel.classList.toggle('is-preview', Boolean(peek));
    const title = el('div', 'unit-title');
    title.append(el('strong', '', tab === 'all' ? '全场状态' : entry.unit.name));
    if (!peek) {
      const tabs = el('div', 'unit-tabs');
      for (const [name, label] of [['status', '状态'], ['skill', '技能'], ['all', '全场']]) {
        const control = button('', label, () => inspect(ctx, entry.unit.id, name, selected?.key));
        control.setAttribute('aria-pressed', String(tab === name));
        tabs.append(control);
      }
      const close = button('unit-close', '×', () => closePanel(ctx));
      close.setAttribute('aria-label', '收起状态详情');
      title.append(tabs, close);
    }
    const body = el('div', 'unit-body');
    body.append(tab === 'all' ? overview(ctx) : tab === 'skill' ? skillView(entry.unit, blocked) : detailView(ctx, entry, selected, peek));
    panel.replaceChildren(title, body);
    if (saved.key === key) {
      for (const details of body.querySelectorAll('details')) details.open = saved.opened.includes(details.textContent);
      body.scrollTop = saved.scroll;
    }
  }
  positionUnitStatuses();
}

// Marker positions come from the live, transformed rings, including mounted riders
// and multi-cell units. Neither the markers nor the inspector size the board.
function drawTrace(ctx, target, source) {
  const svg = ctx.path;
  svg.replaceChildren();
  if (!target) return;
  const shape = (tag, attrs) => {
    const node = document.createElementNS(svg.namespaceURI, tag);
    for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
    svg.append(node);
  };
  const self = !source || target === source;
  if (!self) {
    const angle = Math.atan2(target.y - source.y, target.x - source.x);
    const point = (item, delta) => [item.x + Math.cos(angle) * delta, item.y + Math.sin(angle) * delta];
    const start = point(source, source.r + 3);
    const end = point(target, -target.r - 4);
    if (Math.hypot(target.x - source.x, target.y - source.y) > source.r + target.r + 12) {
      shape('line', {x1:start[0], y1:start[1], x2:end[0], y2:end[1], stroke:'#ffe2a3', 'stroke-dasharray':'4 4'});
      shape('path', {d:'M0 0L-8 4V-4Z', fill:'#ffe2a3', transform:'translate(' + end + ') rotate(' + angle * 180 / Math.PI + ')'});
    }
    shape('circle', {cx:source.x, cy:source.y, r:source.r, stroke:'#75e6ff'});
  }
  shape('circle', {cx:target.x, cy:target.y, r:target.r, stroke:'#ffd783'});
}

function position(ctx) {
  const rect = ctx.layer.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const points = new Map();
  for (const [id, entry] of ctx.entries) {
    if (!entry.group && id !== ctx.trace?.id && id !== ctx.trace?.source) continue;
    const box = entry.anchor.getBoundingClientRect();
    const x = box.left - rect.left + box.width / 2;
    const y = box.top - rect.top + box.height / 2;
    points.set(id, {x, y, r:Math.min(box.width, box.height) / 2 + 3, width:box.width});
  }
  const target = points.get(ctx.trace?.id);
  const source = points.get(ctx.trace?.source);
  for (const [id, point] of points) {
    const group = ctx.entries.get(id).group;
    if (!group) continue;
    group.hidden = point.x < 0 || point.y < 0 || point.x > rect.width || point.y > rect.height;
    if (group.hidden) continue;
    // At board-fit zoom adjacent badges can be wider than the cells.
    let room = Infinity;
    let offset = 0;
    for (const [otherId, other] of points) {
      if (otherId !== id && ctx.entries.get(otherId).group && Math.abs(other.y - point.y) < 17) {
        const gap = Math.abs(other.x - point.x);
        if (gap < 22 && gap < room) {
          // Mounted units can share a cell. Keep the two hit targets distinct.
          const direction = Math.sign(point.x - other.x) || (id < otherId ? -1 : 1);
          offset = direction * (22 - gap) / 2;
        }
        room = Math.min(room, gap);
      }
    }
    const tiny = point.width < 34 || room < 50;
    const counted = group.classList.contains('has-points');
    const wide = counted ? point.width >= 26 && room > (tiny ? 85 : 116) : point.width >= 60 && room > 82;
    group.classList.toggle('is-tiny', tiny);
    group.classList.toggle('is-wide', wide);
    group.classList.toggle('is-dense', room < (counted ? 47 : 36));
    const more = group.querySelector('.is-more.has-extra');
    if (more && !counted) more.textContent = '+' + (ctx.entries.get(id).effects.length - (wide ? 2 : 1));
    // A pair of point chips can be wider than an edge square on a phone.
    const inset = counted ? (wide ? (tiny ? 39 : 55) : Math.min(room / 2, tiny ? 21 : 31)) : 10;
    group.style.left = Math.round(Math.max(inset, Math.min(rect.width - inset, point.x + offset))) + 'px';
    // On a fully zoomed-out board keep the chip between cell centres so
    // it cannot intercept a tap on the square immediately above this unit.
    const bottom = point.y - point.r + (tiny ? 6 : 8);
    const compact = point.width < 24 && !ctx.chess;
    group.style.top = Math.round(Math.max(tiny ? 12 : 18, compact ? point.y - 3 : bottom)) + 'px';
  }
  drawTrace(ctx, target, source);
  if (!ctx.chess) positionCombatCues('battle-readouts');
  if (ctx.panel.hidden) return;
  const host = ctx.host.getBoundingClientRect();
  const left = rect.left - host.left;
  const top = rect.top - host.top;
  const wing = ctx.chess && left >= 300;
  const narrow = !wing && rect.width < 600;
  const endpoints = [target, source].filter(Boolean);
  const roomAbove = Math.min(rect.height, ...endpoints.map(p => p.y - p.r - 19));
  const roomBelow = Math.min(rect.height, ...endpoints.map(p => rect.height - p.y - p.r - 8));
  const roomLeft = Math.min(rect.width, ...endpoints.map(p => p.x - p.r));
  const roomRight = Math.min(rect.width, ...endpoints.map(p => rect.width - p.x - p.r));
  const useLeft = wing || (!narrow && roomLeft > roomRight);
  const useBottom = narrow && roomBelow >= roomAbove;
  const style = ctx.panel.style;
  const height = narrow ? Math.max(185, Math.min(rect.height * 0.59, Math.max(roomAbove, roomBelow))) : rect.height;
  style.maxWidth = Math.floor(wing ? left - 18 : rect.width - 12) + 'px';
  style.maxHeight = Math.floor(Math.min(rect.height, height) - 16) + 'px';
  style.left = useLeft ? (wing ? 8 : left + 6) + 'px' : 'auto';
  style.right = useLeft ? 'auto' : host.right - rect.right + 6 + 'px';
  style.top = useBottom ? 'auto' : top + 8 + 'px';
  style.bottom = useBottom ? host.bottom - rect.bottom + 8 + 'px' : 'auto';
}

export function positionUnitStatuses() {
  if (!active || active.frame) return;
  const ctx = active;
  ctx.frame = requestAnimationFrame(() => {
    ctx.frame = 0;
    if (ctx === active) position(ctx);
  });
}

function bind(ctx) {
  const {host, panel, layer} = ctx;
  const options = {signal: ctx.events.signal};
  const openStatus = link => {
    if (!link) return;
    const id = link.dataset.inspectStatus;
    const effect = link.dataset.inspectCounter && ctx.entries.get(id)?.effects.find(
      item => item.counter?.name === link.dataset.inspectCounter);
    inspect(ctx, id, 'status', effect?.key);
  };
  panel.addEventListener('click', event => openStatus(event.target.closest('[data-inspect-counter]')));
  panel.addEventListener('wheel', event => event.stopPropagation(), {passive:true});
  for (const node of [panel, layer]) {
    node.addEventListener('pointerdown', event => event.stopPropagation());
    node.addEventListener('click', event => event.stopPropagation());
    node.addEventListener('keydown', event => {
      if (['Enter', ' '].includes(event.key)) event.stopPropagation();
    });
  }
  host.addEventListener('click', event => {
    if (event.target.closest('[data-unit-overview]')) {
      if (ctx.pin || ctx.held) closePanel(ctx);
      else inspect(ctx, currentEntry(ctx)?.unit.id, 'all');
    }
    openStatus(event.target.closest('[data-inspect-status]'));
  }, options);
  document.addEventListener('pointerdown', event => {
    if (!(ctx.pin || ctx.held || ctx.peek)) return;
    if (event.target.closest('.unit-inspector,.unit-mark,[data-unit-overview],[data-inspect-status]')) return;
    closePanel(ctx);
  }, {...options, capture:true});
  const release = () => {
    if (!ctx.held) return;
    ctx.held = false;
    updatePanel(ctx);
    ctx.resume = null;
  };
  document.addEventListener('keydown', event => {
    if (event.ctrlKey || event.altKey || event.metaKey || event.isComposing || event.defaultPrevented
      || event.target.closest('input,textarea,select,[contenteditable=true],[aria-modal=true]')
      || !ctx.stage.getClientRects().length || document.querySelector('[aria-modal=true]:not(.hidden):not([hidden]):not([aria-hidden=true])')) return;
    if (event.key === 'Escape' && (ctx.pin || ctx.held || ctx.peek)) {
      closePanel(ctx);
    } else if (event.key.toLowerCase() === 'v' && !event.repeat) {
      if (ctx.pin) ctx.resume = readingPosition(ctx);
      ctx.peek = null;
      ctx.held = true;
      updatePanel(ctx);
    } else return;
    event.preventDefault();
    event.stopPropagation();
  }, {...options, capture:true});
  document.addEventListener('keyup', event => {
    if (event.key.toLowerCase() === 'v') release();
  }, options);
  window.addEventListener('blur', release, options);
}

export function clearUnitStatuses(host) {
  const ctx = active;
  if (!ctx || (host && host !== ctx.host)) return;
  ctx.events.abort();
  ctx.resize.disconnect();
  ctx.layer.remove();
  ctx.panel.remove();
  if (ctx.chess) ctx.toggle?.remove();
  else ctx.toggle?.setAttribute('aria-expanded', 'false');
  ctx.host.classList.remove('is-reading-status');
  active = null;
}

export function renderUnitStatuses({host, stage, units, chess = false, battleId}) {
  if (!host || !stage) return;
  if (!active || active.host !== host || active.battleId !== battleId) {
    clearUnitStatuses();
    const panel = el('section', 'unit-inspector');
    panel.setAttribute('aria-label', '武将状态与技能');
    panel.hidden = true;
    host.append(panel);
    const layer = el('div', 'unit-markers');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    path.setAttribute('aria-hidden', 'true');
    layer.append(path);
    active = {host, battleId, chess, panel, layer, path, entries:new Map(), events:new AbortController(),
      resize:new ResizeObserver(positionUnitStatuses)};
    bind(active);
  }
  const ctx = active;
  if (ctx.stage !== stage) {
    ctx.stage = stage;
    stage.append(ctx.layer);
    ctx.resize.disconnect();
    ctx.resize.observe(stage);
  }
  ctx.toggle = host.querySelector('[data-unit-overview]');
  if (chess && !ctx.toggle) {
    const control = el('button', '', '状态');
    control.type = 'button';
    control.title = '全场状态（按住 V 快速查看）';
    control.dataset.unitOverview = '';
    host.querySelector('.chess-camera')?.append(control);
    ctx.toggle = control;
  }
  const anchors = new Map();
  for (const piece of stage.querySelectorAll('.board-piece[data-unit-id]')) {
    anchors.set(piece.dataset.unitId, piece.querySelector('.piece-ring') || piece);
  }
  const entries = new Map();
  for (const unit of units) {
    const anchor = anchors.get(unit.id);
    if (!anchor || unit.banished) continue;
    const effects = publicEffects(unit);
    const prior = ctx.entries.get(unit.id);
    const points = pointTotals(effects);
    const marks = boardMarks(effects, points);
    const key = JSON.stringify(marks.map(e => [e.key, e.text, e.tone, e.count, e.counter?.limit]));
    const entry = {unit, anchor, effects, points, marks, key};
    // The attachment has its own inspect button. Only the host's status
    // markers belong above the main ring in this square.
    if (effects.length && !anchor.closest?.('.is-attached-unit')) {
      entry.group = prior?.key === key ? prior.group : buildMarkers(ctx, entry);
      if (prior && prior.key !== key) entry.group.classList.add('is-changed');
    }
    entries.set(unit.id, entry);
  }
  for (const [id, entry] of ctx.entries) {
    if (entry.group && entries.get(id)?.group !== entry.group) entry.group.remove();
  }
  ctx.entries = entries;
  if (ctx.peek && !entries.get(ctx.peek.id)?.effects.some(e => e.key === ctx.peek.key)) ctx.peek = null;
  if (ctx.pin && !entries.has(ctx.pin.id)) ctx.pin = null;
  updatePanel(ctx);
  positionUnitStatuses();
}
