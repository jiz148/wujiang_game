// Skill choices, direction pads and large-unit movement share the same space.
// Only its anchor moves with the camera. Placing controls must never pan the board.
import { $ } from '../core/dom.js';
import { actionWheelPosition, wheelViewport } from './action-readability.js';
import { state } from '../core/state.js';

// Reuse the same blocked squares when placing confirmation next to the pad.
const layout = new WeakMap();
export function panelMarks(panel) {
  return layout.get(panel)?.blocked || [];
}

function positionPanel(panel, view, pos, height) {
  panel.style.left = Math.round(pos.left) + "px";
  panel.style.top = Math.round(pos.top) + "px";
  if (!panel.classList.contains("is-choice-panel")) return;
  const help = panel.querySelector(".board-hint__pop");
  if (!help) return;
  // The help bubble is outside the scrollable list. It must also clear
  // the buttons when the menu is at the right or bottom of the screen.
  const x = Math.min(pos.left, view.width - help.offsetWidth - 6);
  const y = pos.top + height + 6;
  help.style.left = Math.round(x - pos.left) + "px";
  help.style.top = Math.round((y + help.offsetHeight <= view.height - 6 ? y
    : Math.max(6, pos.top - help.offsetHeight - 6)) - pos.top) + "px";
}

// Measure the updated footer (its controls can change at each step).
// Stack the pair if it fits without covering any pieces or selectable cells.
export function pairChoiceTools(panel, tools) {
  const space = layout.get(panel);
  if (!space) return false;
  const {view, anchor, obstacles, marks} = space;
  const panelWidth = panel.offsetWidth;
  const panelHeight = panel.offsetHeight;
  const toolsWidth = tools.offsetWidth;
  const toolsHeight = tools.offsetHeight;
  // On a short screen a tall menu may have room beside it but none below.
  for (const side of [false, true]) {
    const width = side ? panelWidth + 6 + toolsWidth : Math.max(panelWidth, toolsWidth);
    const height = side ? Math.max(panelHeight, toolsHeight) : panelHeight + 6 + toolsHeight;
    if (height + 12 > view.height || width + 12 > view.width) continue;
    const pos = actionWheelPosition(view, anchor, null, obstacles, width, height, 6, marks, {pad:true});
    if (pos.overlap) continue;
    positionPanel(panel, view, pos, height);
    tools.style.left = Math.round(pos.left + (side ? panelWidth + 6 : (width - toolsWidth)/2)) + "px";
    tools.style.top = Math.round(pos.top + height - toolsHeight) + "px";
    return true;
  }
  return false;
}

export function placeBoardPanel(panel, board, origin, reserved = []) {
  const stage = $("board-stage").getBoundingClientRect();
  const dock = $("battle-right-rail");
  const view = wheelViewport(stage, dock?.classList.contains("is-open") && dock.getBoundingClientRect());
  if (!view.width || !view.height) return;
  const localBox = r => ({left:r.left - stage.left, right:r.right - stage.left,
    top:r.top - stage.top, bottom:r.bottom - stage.top});
  const choice = panel.classList.contains("is-choice-panel");
  const anchor = origin ? localBox(origin.getBoundingClientRect()) :
    {left:view.width/2, right:view.width/2, top:view.height/2, bottom:view.height/2};
  const moving = panel.classList.contains("large-move-panel");
  const compact = view.width < 650 || view.height < 370;
  const roomBeside = Math.max(anchor.left, view.width - anchor.right);
  const narrowPad = view.width > view.height || (!moving && view.height >= 540 && roomBeside >= 190);
  panel.classList.toggle("is-compact", !choice && compact);
  panel.classList.toggle("is-narrow", !choice && compact && narrowPad);
  panel.style.setProperty("--pad-height", Math.max(44, view.height - 12) + "px");
  panel.style.setProperty("--pad-width", Math.max(44, view.width - 12) + "px");

  const obstacles = [];
  const marks = [];
  // Ignore the transient hover preview. The pad must stay still when the
  // pointer moves from one arrow to another, or while walking a large unit.
  const selectors = moving ? ".is-selected, .has-unit" :
    ".is-selected, .has-unit, .is-target, .is-growth-option, .is-preview";
  const cells = new Set(board.querySelectorAll(choice ? selectors + ", .is-secondary, .is-footprint-destination" : selectors));
  const width = state.battle.board.width;
  for (const {x, y} of reserved) {
    const cell = board.children[y * width + x];
    if (cell && Number(cell.dataset.x) === x && Number(cell.dataset.y) === y) cells.add(cell);
  }
  const blocked = [];
  for (const cell of cells) {
    const rect = cell.getBoundingClientRect();
    const box = localBox(rect);
    if (box.right < 0 || box.left > view.width || box.bottom < 0 || box.top > view.height) continue;
    const strong = cell.matches(".is-selected, .has-unit, .is-target, .is-growth-option") ||
      (choice && cell.classList.contains("is-secondary"));
    if (strong) obstacles.push(box);
    marks.push(box);
    blocked.push({rect, strong});
  }
  layout.set(panel, {blocked, view, anchor, obstacles, marks});
  for (const node of document.querySelectorAll(".battle-surrender:not(.hidden), #bp-focus, .tutorial-guide:not(.hidden)")) {
    if (node.offsetWidth) obstacles.push(localBox(node.getBoundingClientRect()));
  }
  if (choice) {
    // Use a slightly narrower column when the zoomed board nearly fills
    // the stage. Both the choices and the confirm row must fit the gutter.
    const left = marks.length && Math.min(...marks.map(r => r.left));
    const right = marks.length && view.width - Math.max(...marks.map(r => r.right));
    const gutter = Math.max(left, right) - 14;
    panel.classList.toggle("is-slim", gutter >= 244 && gutter < 276);
  }
  const place = () => actionWheelPosition(view, anchor, null, obstacles,
    panel.offsetWidth, panel.offsetHeight, 6, marks, {pad:true});
  let pos = place();
  // When the normal pad doesn't fit beside a wide attack, try the narrower
  // layout before sending the player to the other side of the attack area.
  const distance = p => Math.hypot(
    Math.max(0, p.left - anchor.right, anchor.left - p.left - panel.offsetWidth),
    Math.max(0, p.top - anchor.bottom, anchor.top - p.top - panel.offsetHeight));
  if (!choice && !moving && !compact && distance(pos) > 160) {
    const gap = distance(pos);
    panel.classList.toggle("is-compact", true);
    panel.classList.toggle("is-narrow", true);
    const small = place();
    if (small.overlap <= pos.overlap && distance(small) + 48 < gap) {
      pos = small;
    } else {
      panel.classList.toggle("is-compact", false);
      panel.classList.toggle("is-narrow", false);
    }
  }
  positionPanel(panel, view, pos, panel.offsetHeight);
}
