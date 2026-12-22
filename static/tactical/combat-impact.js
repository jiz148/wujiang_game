export function combatDuration(ms) {
  return globalThis.WujiangBattleFeedback?.duration?.(ms) ?? ms;
}

// A snapshot gives us net HP, not a damage log. Use a matching attack only
// for the timing and direction of the hit, never to infer a health change.
function impactBeat(loss, beats) {
  return beats.find(({event}) => {
    if (event.kind !== 'attack' && event.kind !== 'skill') return false;
    if (event.target_unit_ids?.length) return event.target_unit_ids.includes(loss.actorId);
    return event.target_cells?.some(cell => cell.x === loss.cell?.x && cell.y === loss.cell?.y);
  });
}

function lifeFraction(unit) {
  if (!Number.isFinite(unit?.hp) || !(unit.max_hp > 0)) return null;
  return Math.max(0, Math.min(1, unit.hp / unit.max_hp));
}

// Repeated hits resume from the visible bars, even after a full board repaint.
export function sampleHealth(track, now) {
  const elapsed = (now - track.at) / (track.tempo || 1);
  if (elapsed < 0 && track.previous) return {...sampleHealth(track.previous, now), done:false};
  const progress = (delay, duration) => Math.min(1, Math.max(0, (elapsed - delay) / duration));
  const live = track.to + (track.from - track.to) * (1 - progress(0, track.healing ? 310 : 130)) ** 3;
  const t = progress(260, 510);
  const echo = track.healing ? live : track.trail + (track.to - track.trail) * t * t * (3 - 2 * t);
  return {live, echo:Math.max(live, echo), done:elapsed >= (track.healing ? 310 : 770)};
}

export function createHealthTrails() {
  const tracks = new Map();
  let frame = 0;

  function reset() {
    if (frame) window.cancelAnimationFrame(frame);
    frame = 0;
    tracks.clear();
  }

  function update(before, after, losses, beats, {mirror = false, silent = false} = {}) {
    const reduced = globalThis.WujiangBattleFeedback?.reducedMotion();
    if (!before || reduced) reset();
    const now = Date.now();
    const prior = new Map((before?.units || []).map(unit => [unit.id, unit]));
    const pending = new Map();
    const cues = losses.map(loss => {
      const beat = impactBeat(loss, beats);
      const target = prior.get(loss.actorId);
      const delay = reduced ? 0 : beat?.delay || 0;
      if (!loss.hp) return {...loss, delay};
      pending.set(loss.actorId, delay);
      if (!beat || beat.event.actor_id === loss.actorId) return {...loss, delay};
      const event = beat.event;
      const origin = event.source_cell || prior.get(event.actor_id)?.position;
      if (!origin || !loss.cell) return {...loss, delay};
      const dx = (loss.cell.x - origin.x) * (mirror ? -1 : 1);
      const dy = loss.cell.y - origin.y;
      const strength = Math.min(1, loss.hp / (target?.max_hp || 1));
      const sound = !silent && event.kind === 'attack' && !['tower', 'cannon'].includes(event.metadata?.sound);
      return {...loss, delay, impact:{angle:Math.atan2(dy, dx), strength, sound}};
    });
    if (!before || reduced) return cues;
    const visible = new Set();
    for (const unit of after.units || []) {
      const old = prior.get(unit.id);
      if (!old?.position || !unit.position || old.banished || unit.banished ||
          old.destroyed || unit.destroyed || old.alive === false || unit.alive === false) continue;
      const from = lifeFraction(old);
      const to = lifeFraction(unit);
      if (from == null || to == null || old.max_hp !== unit.max_hp) continue;
      visible.add(unit.id);
      if (to === from) continue;
      const existing = tracks.get(unit.id);
      const at = now + Math.min(combatDuration(420), pending.get(unit.id) || 0);
      const last = existing ? sampleHealth(existing, at) : {live:from, echo:from};
      const healing = to > from;
      tracks.set(unit.id, {
        // Finish the preceding hit while the next projectile travels.
        at, tempo:combatDuration(1), previous:at > now ? existing : null,
        from:healing ? Math.min(from, last.live) : last.live,
        trail:last.echo, to, healing,
      });
    }
    for (const id of tracks.keys()) if (!visible.has(id)) tracks.delete(id);
    return cues;
  }

  // Resolve DOM references once per board render, never inside the animation loop.
  function bind(stage, selectedBar = null, selectedId = null) {
    if (!tracks.size || !stage) return;
    const pieces = new Map(Array.from(stage.querySelectorAll('[data-unit-id].board-piece, .mount-health-badge[data-unit-id]'),
      piece => [piece.dataset.unitId, piece]));
    for (const [id, track] of tracks) {
      track.piece = pieces.get(String(id));
      track.percent = track.piece?.querySelector('.autochess-piece-health');
      track.bar = String(id) === selectedId ? selectedBar : null;
    }
    paint();
  }

  function paint() {
    const now = Date.now();
    const finish = document.visibilityState === 'hidden' || globalThis.WujiangBattleFeedback?.reducedMotion();
    for (const [id, track] of tracks) {
      const {live, echo, done} = sampleHealth(track, finish ? Infinity : now);
      if (now >= track.at) track.previous = null;
      if (track.percent) {
        const label = Math.round(live * 100) + '%';
        if (track.percent.textContent !== label) track.percent.textContent = label;
      }
      for (const node of [track.piece, track.bar]) {
        if (!node?.isConnected) continue;
        if (node === track.piece && node.classList.contains('board-piece')) {
          node.style.setProperty('--hp-angle', live * 360 + 'deg');
          node.style.setProperty('--hp-echo-angle', echo * 360 + 'deg');
        } else {
          node.style.setProperty('--hp-live', live * 100 + '%');
          node.style.setProperty('--hp-echo', echo * 100 + '%');
        }
      }
      if (done) tracks.delete(id);
    }
    if (tracks.size && !frame) {
      frame = window.requestAnimationFrame(() => {
        frame = 0;
        paint();
      });
    }
  }
  return {tracks, reset, bind, update};
}

export const battleHealth = createHealthTrails();
export const chessHealth = createHealthTrails();

export function bindBattleHealth() {
  if (!battleHealth.tracks.size) return;
  const card = document.getElementById('selected-card');
  battleHealth.bind(document.getElementById('board-stage'), card?.querySelector('.selected-card__bar'), card?.dataset.unitId);
}

// Only the piece moves. Keep the grid, hit areas and camera stationary.
export function nudgePiece(stage, id, angle, distance, windup = 0) {
  if (!stage?.querySelectorAll || globalThis.WujiangBattleFeedback?.reducedMotion()) return;
  const piece = [...stage.querySelectorAll('.board-piece[data-unit-id]')].find(item => item.dataset.unitId === String(id));
  const ring = piece?.querySelector('.piece-ring');
  if (!ring?.animate) return;
  if (windup && ring.offsetWidth) distance = Math.min(distance, ring.offsetWidth * .2);
  const offset = factor => (Math.cos(angle) * distance * factor) + 'px ' + (Math.sin(angle) * distance * factor) + 'px';
  const duration = windup ? windup + combatDuration(135) : combatDuration(235);
  const contact = windup ? windup / duration : .14;
  ring.animate([
    {translate:offset(0), offset:0},
    ...(windup ? [{translate:offset(-.45), offset:windup * .38 / duration}] : []),
    {translate:offset(1), offset:contact, filter:windup ? 'none' : 'brightness(1.65)'},
    {translate:offset(-.18), offset:Math.max(contact, .74), filter:'none'},
    {translate:offset(0), offset:1},
  ], {duration, easing:'linear'});
}

export function attackWindup(stage, event, motion, flight, mirror = false) {
  if (!flight || motion?.kind !== 'melee') return;
  const {source, target} = motion;
  const angle = Math.atan2(target.y - source.y, (target.x - source.x) * (mirror ? -1 : 1));
  nudgePiece(stage, event.actor_id, angle, 9, flight);
}
