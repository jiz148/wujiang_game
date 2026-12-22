// Field markers live in a scaled square. Keep their explanation in the
// unscaled stage and use the same collision rules as the action wheel.
import { actionWheelPosition } from './action-readability.js';
import { fieldEffectsByCell, isBoardTargetSelectionActive } from './targeting.js';
import { fieldEffectDuration } from './vfx.js';

let active;

function place(ctx) {
  const {stage, card, marker} = ctx;
  const frame = stage.getBoundingClientRect();
  const local = node => {
    const box = node.getBoundingClientRect();
    return {left:box.left-frame.left, right:box.right-frame.left,
      top:box.top-frame.top, bottom:box.bottom-frame.top};
  };
  const obstacles = [...stage.querySelectorAll(
    '.board-piece, .unit-mark-group, #turn-advice, #action-wheel, .battle-action-cue, .battle-loss, .chain-badge'
  )].map(local).filter(r => r.right > r.left && r.bottom > r.top);
  const spot = actionWheelPosition(frame, local(marker.closest('.cell')), local(ctx.board),
    obstacles, card.offsetWidth, card.offsetHeight, 8, [], {pad:true});
  card.style.left = spot.left + 'px';
  card.style.top = spot.top + 'px';
}

function bind(board, stage) {
  const events = new AbortController();
  const opts = {signal:events.signal};
  const ctx = {board, stage, events};
  const card = ctx.card = document.createElement('aside');
  card.className = 'field-inspector';
  card.setAttribute('aria-label', '格子上的场地效果');
  function close() {
    card.remove();
    ctx.marker = null;
    ctx.pinned = false;
  }
  ctx.close = close;
  function show(marker, pin) {
    if (!marker || (ctx.pinned && !pin)) return;
    if (ctx.marker === marker && ctx.pinned && pin) return close();
    const {x,y} = marker.closest('.cell').dataset;
    const entries = fieldEffectsByCell().get(x + ',' + y);
    if (!entries?.length) return close();
    ctx.marker = marker;
    ctx.pinned = pin;
    card.classList.toggle('is-pinned', pin);
    card.replaceChildren();
    const caption = document.createElement('div');
    caption.textContent = '场地效果 · ' + (Number(x)+1) + ' 列 ' + (Number(y)+1) + ' 行';
    card.append(caption);
    if (pin) {
      const dismiss = document.createElement('button');
      dismiss.type = 'button';
      dismiss.textContent = '关闭';
      dismiss.onclick = close;
      caption.append(dismiss);
    }
    for (const effect of entries) {
      const title = document.createElement('strong');
      title.textContent = effect.name + ' · ' + fieldEffectDuration(effect);
      const description = document.createElement('p');
      description.textContent = effect.description || '此格受该场地效果影响。';
      card.append(title, description);
    }
    if (!pin && !marker.closest('.cell').matches(':focus-visible')) {
      const note = document.createElement('small');
      note.textContent = '点击标记固定查看';
      card.append(note);
    }
    stage.append(card);
    card.scrollTop = 0;
    place(ctx);
  }
  board.addEventListener('pointerover', e => {
    const marker = e.target.closest('.cell-effects');
    if (e.pointerType !== 'touch' && marker && marker !== ctx.marker) show(marker, false);
  }, opts);
  board.addEventListener('pointerout', e => {
    if (!ctx.pinned && ctx.marker?.contains(e.target) && !ctx.marker.contains(e.relatedTarget)) close();
  }, opts);
  board.addEventListener('focusin', e => {
    if (e.target.matches('.cell:focus-visible')) show(e.target.querySelector('.cell-effects'), false);
  }, opts);
  board.addEventListener('focusout', () => { if (!ctx.pinned) close(); }, opts);
  // Read the small corner separately. A press anywhere else still selects
  // the unit. In targeting mode the entire cell belongs to the action.
  board.addEventListener('pointerdown', e => {
    if (e.target.closest('.cell-effects')) e.stopPropagation();
  }, opts);
  board.addEventListener('click', e => {
    const marker = e.target.closest('.cell-effects');
    if (!marker) return;
    e.stopPropagation();
    show(marker, true);
  }, {...opts, capture:true});
  document.addEventListener('pointerdown', e => {
    if (ctx.marker && !card.contains(e.target) && !ctx.marker.contains(e.target)) close();
  }, {...opts, capture:true});
  document.addEventListener('keydown', e => {
    if (ctx.marker && e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      close();
    }
  }, {...opts, capture:true});
  for (const name of ['pointerdown','wheel','click']) card.addEventListener(name, e => e.stopPropagation());
  stage.addEventListener('wheel', close, {...opts, passive:true});
  window.addEventListener('resize', close, opts);
  return ctx;
}

export function syncFieldInspector(stage, battle) {
  const enabled = battle?.field_effects?.length && !isBoardTargetSelectionActive();
  const board = enabled && stage.querySelector('#board');
  if (active && active.board !== board) {
    active.close();
    active.events.abort();
    active.board.classList.remove('can-read-fields');
    active = null;
  }
  if (!board) return;
  if (!active) {
    active = bind(board, stage);
    board.classList.add('can-read-fields');
  }
  if (active.marker && !board.contains(active.marker)) active.close();
  else if (active.marker) place(active);
}
