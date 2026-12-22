// A reading aid only. The board keeps its own click targets, overlays and selection.
import { state } from '../../core/state.js';
import { bundleFor, unitOccupiedCells, viewerTeamId } from '../../core/net.js';
import { actionAim } from '../action-aim.js';
import { enemyRange } from '../move-reach.js';

function fromKeys(keys) {
  return Array.from(keys, key => {
    const [x, y] = key.split(',').map(Number);
    return {x,y};
  });
}

// Heat-source burst is relative to last_position, NOT each occupied square.
function burstArea({x, y}, board) {
  const cells = [];
  for (let j = Math.max(y-5, 0); j <= Math.min(y+5, board.height-1); j++) {
    for (let i = Math.max(x-5, 0); i <= Math.min(x+5, board.width-1); i++) cells.push({x:i,y:j});
  }
  return cells;
}

export function adviceHighlight(subject, enemy, entry) {
  const battle = state.battle;
  if (!battle?.board || !subject?.position || subject.banished || subject.alive === false) return null;
  if (enemy && subject.statuses?.some(s => s.name === '隐身') && !subject.stealth_revealed) return null;
  if (entry.cells?.length) {
    const label = {move:'移动落点', attack:'普攻目标', support:'配合位置', danger:'注意位置'};
    return {...entry, caption:entry.caption || label[entry.tone]};
  }
  if (subject.hero_code === 'excel_r351' && entry.slot === (enemy ? 0 : 2)
      && subject.traits?.some(t => t.name === '热源死爆')) {
    return {tone:'danger', cells:burstArea(subject.position, battle.board), caption:'被破坏时波及'};
  }
  if (enemy) {
    const cells = fromKeys(enemyRange(viewerTeamId(), subject.id));
    if (cells.length) return {cells, tone:'danger', caption:'敌方普攻参考'};
  } else if (entry.slot != null) {
    // Reuse exactly the same public preview as hovering the action itself.
    const actions = bundleFor(subject.id)?.actions?.actions || [];
    const named = actions.filter(a => a.available !== false && a.name?.length >= 2
      && entry.text.includes(a.name)).sort((a,b) => b.name.length - a.name.length);
    for (const action of named) {
      const aim = actionAim(action, subject);
      if (aim?.cells.size) {
        return {cells:fromKeys(aim.cells), tone:aim.tone === 'attack' ? 'attack' : 'support',
          caption:action.name + ' · ' + aim.hint};
      }
    }
  }
  return {cells:unitOccupiedCells(subject), tone:enemy ? 'danger' : 'support', caption:'所在位置'};
}

// The mobile drawer and zoom can put every marked square out of sight.
// In that case show a temporary locator without moving the camera or
// re-rendering other units (which could include unrevealed pieces).
function locateOffscreen(voice, board, cue, subject) {
  const stage = document.getElementById('board-stage').getBoundingClientRect();
  const bounds = board.getBoundingClientRect();
  const {width, height} = state.battle.board;
  const obstacles = [voice.parentElement, document.querySelector('#battle-right-rail.is-open')]
    .filter(Boolean).map(e => e.getBoundingClientRect());
  const buttons = Array.from(document.querySelectorAll('#action-wheel button'), el => el.getBoundingClientRect());
  const w = bounds.width / width;
  const h = bounds.height / height;
  voice.toggleAttribute('data-cover', buttons.some(r => r.width && cue.cells.some(p => {
    const x = bounds.left + p.x*w;
    const y = bounds.top + p.y*h;
    return r.left < x+w && r.right > x && r.top < y+h && r.bottom > y;
  })));
  const inside = (b,x,y) => x >= b.left && x <= b.right && y >= b.top && y <= b.bottom;
  if (cue.cells.some(p => {
    const x = bounds.left + (p.x + .5) * bounds.width / width;
    const y = bounds.top + (p.y + .5) * bounds.height / height;
    return inside(stage,x,y) && !obstacles.some(r => inside(r,x,y));
  })) return;
  const map = document.createElement('canvas');
  map.className = 'advice-locator';
  map.setAttribute('aria-hidden', 'true');
  const step = Math.max(3, Math.floor(240 / Math.max(width, height)));
  map.width = step * width;
  map.height = step * height;
  const ctx = map.getContext('2d');
  if (!ctx) return;
  const tile = (x,y) => ctx.fillRect(x * step, y * step, step - 1, step - 1);
  ctx.fillStyle = '#234255';
  for (let x = 0; x < width; x++) for (let y = 0; y < height; y++) tile(x,y);
  ctx.fillStyle = getComputedStyle(voice).getPropertyValue('--cue');
  for (const p of cue.cells) tile(p.x,p.y);
  ctx.strokeStyle = '#fff';
  ctx.lineWidth = Math.max(1, step / 7);
  for (const p of unitOccupiedCells(subject)) {
    ctx.beginPath();
    ctx.arc((p.x+.5)*step, (p.y+.5)*step, step*.32, 0, Math.PI*2);
    ctx.stroke();
  }
  map.classList.toggle('above', stage.bottom - obstacles[0].bottom < 156
    && obstacles[0].top - stage.top > 134);
  voice.append(map);
}

export function bindHighlight(voice, preview, pause, resume) {
  let active = false;
  let held;
  let marked = [];
  const clearMarks = () => {
    for (const cell of marked) cell.removeAttribute('data-advice-mark');
    marked = [];
    voice.querySelector('.advice-locator')?.remove();
  };
  const show = () => {
    if (!voice.isConnected || state.selectedActionCode || state.battle?.pending_chain) return hide();
    const {subject, enemy, entries, index} = preview();
    const cue = adviceHighlight(subject, enemy, entries[index]);
    if (!cue?.cells.length) return hide();
    active = true;
    pause();
    clearMarks();
    voice.dataset.caption = cue.caption;
    voice.dataset.tone = cue.tone;
    const board = document.getElementById('board');
    const {width, height} = state.battle.board;
    for (const {x, y} of cue.cells) {
      if (x < 0 || y < 0 || x >= width || y >= height) continue;
      const cell = board.children[y * width + x];
      if (!cell) continue;
      cell.dataset.adviceMark = cue.tone;
      marked.push(cell);
    }
    locateOffscreen(voice, board, cue, subject);
  };
  const hide = () => {
    const wasActive = active;
    clearTimeout(held);
    active = false;
    clearMarks();
    delete voice.dataset.caption;
    delete voice.dataset.tone;
    voice.removeAttribute('data-cover');
    if (wasActive) resume();
  };
  voice.tabIndex = 0;
  voice.addEventListener('pointerenter', event => {
    if (event.pointerType === 'mouse' && !event.buttons) show();
  });
  voice.addEventListener('pointerdown', event => {
    if (event.pointerType !== 'touch' || !event.isPrimary) return;
    clearTimeout(held);
    held = setTimeout(show, 350);
  });
  voice.addEventListener('contextmenu', event => event.preventDefault());
  voice.addEventListener('pointerup', event => { if (event.pointerType === 'touch') hide(); });
  voice.addEventListener('pointercancel', hide);
  voice.addEventListener('pointerleave', hide);
  voice.addEventListener('focus', () => { if (voice.matches(':focus-visible')) show(); });
  voice.addEventListener('blur', hide);
  window.addEventListener('blur', hide);
  return {hide, refresh:() => { if (active) show(); }};
}
