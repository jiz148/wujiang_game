// 只读公开战斗帧。文字停留时间独立于弹道、轮询和行动时限。
import { combatDuration, nudgePiece } from './combat-impact.js';
import { battleTeamLabel } from './teams.js';

const defenseNames = {
  shield: '护盾抵挡', shield_break: '破盾', shield_half_break: '护盾减伤',
  magic_immunity: '魔法免疫', dodge: '闪避', physical_immunity: '物理免疫',
};

export function describeCombatAction(event, battle, focusSide = null) {
  const units = new Map([...(battle?.destroyed_units || []), ...(battle?.units || [])]
    .map(unit => [String(unit.id), unit]));
  const visibleName = unit => {
    if (!unit?.name || !unit.player_id) return unit?.name;
    if (unit.owner_seat_id && battle?.units?.some(other => other.name === unit.name
      && other.player_id === unit.player_id && other.owner_seat_id && other.owner_seat_id !== unit.owner_seat_id)) {
      return `席位 ${unit.owner_seat_id}·${unit.name}`;
    }
    if (!battle?.units?.some(other => other.name === unit.name && other.player_id !== unit.player_id)) return unit.name;
    if (battle?.team_ids?.length > 2) return battleTeamLabel(unit.player_id) + '·' + unit.name;
    const side = focusSide == null ? unit.player_id + '队' :
      Number(focusSide) === Number(unit.player_id) ? '己方' : '对方';
    return side + '·' + unit.name;
  };
  const record = event.actor_name ? event : battle?.actions?.find(item => item.id === event.id);
  const targets = (event.target_unit_ids || []).map(id => visibleName(units.get(String(id)))).filter(Boolean);
  const defending = event.kind === 'defense';
  const actorId = (defending && event.target_unit_ids?.[0]) || event.actor_id;
  const unit = units.get(String(actorId));
  const actor = visibleName(unit) || (defending ? record?.target_names?.[0] : record?.actor_name) || '战场效果';
  const type = {move:'移动', attack:'攻击', defense:'防御', skill:'技能'}[event.kind] || '技能';
  const action = defending && event.defense_reason
    ? (defenseNames[event.defense_reason] || '防御生效') : event.display_name || type;
  const names = targets.length ? targets : (record?.target_names || []);
  const target = defending || event.kind === 'move' || (names.length === 1 && event.target_unit_ids?.[0] === actorId)
    ? '' : (names[0] || '') + (names.length > 1 ? ' 等' + names.length + '人' : '');
  const cell = unit?.position || unit?.last_position || (defending && event.target_cells?.[0]) || event.source_cell;
  const text = actor + ' · ' + action + (target ? ' → ' + target : '');
  return {actor, actorId, cell, action, type, target, text};
}

// 同一帧可能包含多段伤害、回复和支付。只在单位处显示实际净减少量，不推测来源。
export function combatLosses(before, after) {
  if (!before || !after) return [];
  const units = new Map((after.units || []).map(unit => [unit.id, unit]));
  const dead = new Map((after.destroyed_units || []).map(unit => [unit.id, unit]));
  const losses = [];
  function decrease(a, b, precision) {
    if (!Number.isFinite(a) || !Number.isFinite(b)) return 0;
    return Math.max(0, Math.round((a - b) * precision) / precision);
  }
  for (const prior of before.units || []) {
    if (!prior.position || prior.banished || prior.alive === false || prior.destroyed) continue;
    const current = units.get(prior.id) || dead.get(prior.id);
    if (!current || current.banished) continue;
    const hp = decrease(prior.hp, current.hp, 10000);
    const mana = decrease(prior.mana, current.mana, 100);
    if (hp || mana) losses.push({
      actorId: prior.id, actor: prior.name, cell: current.position || current.last_position || prior.position,
      hp, mana,
    });
  }
  return losses;
}

// Missing a unit in the next frame can mean hidden or banished. Only a
// public defeat record (or explicit death) can shatter a piece's outline.
export function unitTransitions(before, after, beats = []) {
  if (!before?.units?.length || !after?.units) return [];
  const prior = new Map(before.units.map(unit => [unit.id, unit]));
  const current = new Map(after.units.map(unit => [unit.id, unit]));
  const fallen = new Map((after.destroyed_units || []).map(unit => [unit.id, unit]));
  const visible = unit => unit?.position && !unit.banished && !unit.destroyed && unit.alive !== false
    && (unit.stealth_revealed || !unit.statuses?.some(s => s.name === '隐身' || s === '隐身'));
  const transitions = [];
  for (const unit of prior.values()) {
    if (!visible(unit)) continue;
    const next = current.get(unit.id);
    const death = next ? (next.destroyed || next.alive === false) : fallen.has(unit.id);
    if (!death || next?.banished) continue;
    const cell = next?.last_position || fallen.get(unit.id)?.last_position || unit.position;
    const beat = beats.find(({event}) => ['attack','skill'].includes(event.kind)
      && (event.target_unit_ids?.includes(unit.id) ||
        event.target_cells?.some(p => p.x === cell.x && p.y === cell.y)));
    transitions.push({kind:'fallen', actorId:unit.id, cell, delay:beat?.delay || 0});
  }
  for (const unit of current.values()) {
    if (!unit.is_summon || prior.has(unit.id) || !visible(unit)) continue;
    const cell = unit.position;
    const beat = beats.find(({event}) => event.kind === 'skill'
      && event.target_cells?.some(p => p.x === cell.x && p.y === cell.y));
    transitions.push({kind:'summon', actorId:unit.id, cell, delay:beat?.delay || 0});
  }
  return transitions;
}

// 两种战场共用布局；浮字层独立于每次换帧都会重建的自走棋棋盘。
const cueLayers = new Map();
function dropCue(id, entries, entry) {
  window.clearTimeout(entry.timer);
  if (entry.contactTimer) window.clearTimeout(entry.contactTimer);
  entry.node.remove();
  if (!entry.transition) entry.marker.remove();
  entries.delete(entry);
  if (!entries.size) cueLayers.delete(id);
}

export function clearCombatCues(id) {
  const entries = cueLayers.get(id);
  if (!entries) return;
  for (const entry of entries) dropCue(id, entries, entry);
}

function cueSpan(className, text) {
  const span = document.createElement('span');
  span.className = className;
  span.textContent = text;
  return span;
}

// Share the board's camera-aware anchor and cleanup. These are decorative
// outlines only, with no extra text, hit area or duplicate unit markup.
export function showUnitTransitions(id, before, after, beats, mirror = false) {
  if (globalThis.WujiangBattleFeedback?.reducedMotion() || document.visibilityState === 'hidden') return;
  const layer = document.getElementById(id);
  if (!layer?.append) return;
  const updates = unitTransitions(before, after, beats);
  if (!updates.length) return;
  const entries = cueLayers.get(id) || new Set();
  cueLayers.set(id, entries);
  for (const data of updates) {
    const node = document.createElement('i');
    node.className = 'combat-transition is-' + data.kind;
    node.setAttribute('aria-hidden', 'true');
    const duration = combatDuration(data.kind === 'summon' ? 650 : 560);
    node.style.setProperty('--life-duration', duration + 'ms');
    node.style.setProperty('--life-delay', data.delay + 'ms');
    for (const angle of [0, 60, 120, 180, 240, 300]) {
      const spark = document.createElement('i');
      spark.style.rotate = angle + 'deg';
      node.append(spark);
    }
    const entry = {data, node, marker:node, mirror, transition:true};
    entries.add(entry);
    layer.append(node);
    entry.timer = window.setTimeout(() => dropCue(id, entries, entry), duration + data.delay);
  }
  positionCombatCues(id);
}

function mountCue(id, data, duration, mirror, loss, delay = 0) {
  const layer = document.getElementById(id);
  if (!layer?.append || document.visibilityState === 'hidden') return;
  const entries = cueLayers.get(id) || new Set();
  cueLayers.set(id, entries);
  const node = document.createElement('div');
  node.style.setProperty('--cue-duration', duration + 'ms');
  if (loss) {
    node.className = 'battle-loss';
    if (data.hp) node.append(cueSpan('battle-loss__hp', '血 −' + data.hp));
    if (data.mana) node.append(cueSpan('battle-loss__mana', '魔 −' + data.mana));
    for (const [i, text] of (data.changes || []).entries()) {
      const line = cueSpan('battle-loss__change', text);
      if (data.trends?.[i]) line.dataset.trend = data.trends[i];
      node.append(line);
    }
    node.setAttribute('aria-label', data.actor + ' ' + node.textContent);
  } else {
    node.className = 'battle-action-cue is-' + data.kind;
    node.append(cueSpan('battle-action-cue__actor', data.actor));
    if (data.action !== data.type) node.append(cueSpan('battle-action-cue__type', data.type));
    node.append(cueSpan('battle-action-cue__name', data.action));
  }
  const entry = {node, data, mirror, loss};
  entries.add(entry);
  // 同一个单位的连续动作都保留文字，只描一层轮廓。
  for (const old of entries) {
    if (old === entry || old.data.actorId !== data.actorId || old.loss !== loss) continue;
    // At high playback speeds a new status balance supersedes the previous
    // one. Never discard a damage or mana receipt with it.
    if (data.changes && old.data.changes && !old.data.hp && !old.data.mana) dropCue(id, entries, old);
    else old.marker.remove();
  }
  const marker = document.createElement('i');
  marker.className = 'combat-focus ' + (loss ? (data.hp ? 'is-hit' : 'is-mana') : 'is-acting');
  if (loss && !data.hp && !data.mana) marker.hidden = true;
  if (delay) node.style.animationDelay = marker.style.animationDelay = delay + 'ms';
  entry.marker = marker;
  layer.append(marker, node);
  if (loss && data.impact) {
    const {angle, strength, sound} = data.impact;
    if (!globalThis.WujiangBattleFeedback?.reducedMotion()) marker.classList.add('has-impact');
    const contact = () => {
      if (document.visibilityState === 'hidden' || !layer.isConnected) return;
      const stage = id === 'chess-readouts'
        ? document.querySelector('.autochess-board-stage') : document.getElementById('board-stage');
      if (!stage?.getClientRects().length) return;
      if (sound) globalThis.WujiangBattleFeedback?.impact?.(strength);
      if (globalThis.WujiangBattleFeedback?.reducedMotion()) return;
      nudgePiece(stage, data.actorId, angle, 2.4 + 3.6 * Math.sqrt(strength));
      const sparks = document.createElement('span');
      sparks.className = 'impact-sparks';
      sparks.style.rotate = angle + 'rad';
      sparks.style.scale = String(.82 + .45 * Math.sqrt(strength));
      for (const direction of [-63, -29, 8, 39, 71]) {
        const shard = document.createElement('i');
        shard.style.rotate = direction + 'deg';
        sparks.append(shard);
      }
      marker.append(sparks);
    };
    if (delay) entry.contactTimer = window.setTimeout(contact, delay);
    else contact();
  }
  entry.timer = window.setTimeout(() => dropCue(id, entries, entry), duration + delay);
}

export function showCombatAction(id, event, battle, duration, mirror = false, focusSide = null) {
  mountCue(id, {...describeCombatAction(event, battle, focusSide), kind:event.kind}, duration, mirror, false);
  positionCombatCues(id);
}

export function showCombatLosses(id, losses, duration, mirror = false) {
  for (const loss of losses) mountCue(id, loss, loss.changes ? 2450 : duration, mirror, true, loss.delay || 0);
  if (losses.length) positionCombatCues(id);
}

export function positionCombatCues(id) {
  const entries = cueLayers.get(id);
  if (!entries?.size) return;
  const layer = document.getElementById(id);
  const stage = id === 'chess-readouts'
    ? document.querySelector('.autochess-board-stage') : document.getElementById('board-stage');
  if (!layer || !stage) return;
  const host = layer.getBoundingClientRect();
  const bounds = stage.getBoundingClientRect();
  if (!host.width || !bounds.width) return;
  const pieces = new Map([...stage.querySelectorAll('.board-piece[data-unit-id]')]
    .map(piece => [piece.dataset.unitId, piece.getBoundingClientRect()]));
  const occupied = [...pieces.values()];
  // A lingering cue from the previous hit should give the upcoming landing
  // cell the same clearance as a piece, without cutting its reading time.
  const landing = id === 'battle-readouts' && stage.querySelector('.cell.is-ai-current');
  if (landing) occupied.push(landing.getBoundingClientRect());
  // A status tag can extend beyond its unit's ring. Reserve its actual
  // unscaled rectangle, along with any controls the player may be reading.
  const placed = id === 'battle-readouts' ? [...stage.querySelectorAll(
    '#action-wheel, #selection-tools, #turn-advice, .unit-mark-group, .chain-badge, .mount-health-badge, .field-inspector'
  ), document.getElementById('chain-response')]
    .map(node => node?.getBoundingClientRect?.())
    .filter(box => box?.width && box.height) : [];
  const clamp = (v, min, max) => Math.max(min, Math.min(max, v));
  const overlaps = (a, b) => a.left < b.right + 3 && a.right > b.left - 3 &&
    a.top < b.bottom + 3 && a.bottom > b.top - 3;
  // 同一批先量尺寸，再统一写位置。新动作优先，较早的提示可向外让位。
  const measured = Array.from(entries, entry => {
    const {data, mirror, node} = entry;
    let rect = pieces.get(String(data.actorId));
    if (!rect && data.cell) {
      const x = mirror ? mirror - 1 - data.cell.x : Number(data.cell.x);
      rect = stage.querySelector(`.cell[data-x="${x}"][data-y="${Number(data.cell.y)}"]`)?.getBoundingClientRect();
    }
    return {...entry, rect, w:node.offsetWidth, h:node.offsetHeight};
  }).reverse();
  let currentAction = true;
  for (const {rect, node, marker, transition, loss, w, h} of measured) {
    const visible = rect && rect.bottom > bounds.top && rect.top < bounds.bottom &&
      rect.right > bounds.left && rect.left < bounds.right;
    marker.style.visibility = node.style.visibility = visible ? 'visible' : 'hidden';
    if (!visible) continue;
    const cx = rect.left + rect.width / 2;
    const cy = rect.top + rect.height / 2;
    Object.assign(marker.style, {left:rect.left - host.left + 'px', top:rect.top - host.top + 'px',
      width:rect.width + 'px', height:rect.height + 'px'});
    if (transition) continue;
    const ideal = cx - w / 2;
    let best;
    const consider = (left, top, edge, cost) => {
      if (top < bounds.top || top + h > bounds.bottom || left < bounds.left || left + w > bounds.right) return;
      const box = {left, top, right:left + w, bottom:top + h, edge};
      const score = placed.filter(r => overlaps(box,r)).length * 100 +
        occupied.filter(r => overlaps(box,r)).length * 6 + cost;
      if (!best || score < best.score) best = {...box, score};
    };
    for (const below of [loss, !loss]) {
      for (const shift of [0, -w * .36, w * .36]) {
        const left = clamp(ideal + shift, bounds.left + 4, bounds.right - w - 4);
        const top = below ? rect.bottom + 10 : rect.top - h - 10;
        consider(left, top, below ? 'below' : 'above', (below !== loss ? 2 : 0) + Math.abs(shift) / w);
      }
    }
    for (const shift of [0, -h * .32, h * .32]) {
      const top = cy - h / 2 + shift;
      consider(rect.right + 9, top, 'right', 3 + Math.abs(shift) / h);
      consider(rect.left - w - 9, top, 'left', 3 + Math.abs(shift) / h);
    }
    // Named actions can use a second row or a clear strip beside a dense
    // group. Anonymous numbers must stay next to the affected piece.
    if (!loss && (!best || best.score >= 6)) {
      const x = clamp(ideal, bounds.left + 4, bounds.right - w - 4);
      consider(x, rect.top - 2 * h - 16, 'stacked', 5);
      consider(x, rect.bottom + h + 16, 'stacked', 5);
      const y = clamp(cy - h / 2, bounds.top + 4, bounds.bottom - h - 4);
      consider(rect.left - w - rect.width - 16, y, 'stacked', 5);
      consider(rect.right + rect.width + 16, y, 'stacked', 5);
    }
    if (!best || best.score >= 100 || (!loss && !currentAction && best.score >= 6)) {
      node.style.visibility = 'hidden';
      continue;
    }
    if (!loss) {
      node.classList.toggle('is-prior', !currentAction);
      currentAction = false;
    }
    placed.push(best);
    node.dataset.edge = best.edge;
    node.style.left = best.left - host.left + 'px';
    node.style.top = best.top - host.top + 'px';
    const horizontal = best.edge === 'right' || best.edge === 'left';
    const anchor = horizontal ? clamp(cy - best.top, 7, h - 7) : clamp(cx - best.left, 7, w - 7);
    node.style.setProperty('--cue-anchor', anchor + 'px');
  }
}
