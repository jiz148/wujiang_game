// The roster maps a skill to its source text when the kit is built. Never
// search the hero's free-form biography for a similarly named skill.
function matchingBattleSkill(action, unit) {
  if (action.kind !== "skill" || !action.code || action._mimicSourceId || action._copyWrapperCode) return null;
  if (action.unit_id && action.unit_id !== unit?.id) return null;
  const matches = unit?.skills?.filter(skill => skill.code === action.code) || [];
  if (matches.length !== 1) return null;
  const skill = matches[0];
  if (action.id && skill.id && skill.id !== action.id) return null;
  if ((action.action_name || action.name) !== skill.name) return null;
  return skill;
}

// Reaction options carry the action code, but usually omit costs and limits.
export function actionWithSkillDetails(action, unit) {
  const skill = matchingBattleSkill(action, unit);
  return skill ? { ...skill, ...action } : action;
}

export function actionSkillText(action, unit) {
  const skill = actionWithSkillDetails(action, unit);
  const fragment = (skill.source_fragment || "").trim();
  const name = skill.action_name || skill.name;
  // A bare title (sometimes prefixed by the ultimate or a cost marker)
  // carries no effect text. Keep the live skill description in that case.
  const title = fragment.replace(/^[￥¥]\s*/, "").replace(/【\d+(?:\.\d+)?】?/, "").trim();
  const original = !title || title === name ? "" : fragment;
  const description = (skill.description || "").trim();
  return { original, supplement: original === description ? "" : description };
}

function coveredArea(box, left, top, width, height) {
  const dx = Math.min(left + width, box.right) - Math.max(left, box.left);
  const dy = Math.min(top + height, box.bottom) - Math.max(top, box.top);
  return Math.max(0, dx) * Math.max(0, dy);
}

// Keep the buttons stationary while comparing skills. Only the explanation
// moves, preferring a clear strip next to the wheel or a free corner.
export function actionHintPosition(stage, anchor, obstacles, marks, width, height) {
  const leftEdge = stage.left + 7;
  const rightEdge = stage.right - width - 7;
  const topEdge = stage.top + 7;
  const bottomEdge = stage.bottom - height - 7;
  const center = (anchor.left + anchor.right - width) / 2;
  const middle = (anchor.top + anchor.bottom - height) / 2;
  const xs = [center, anchor.left, anchor.right - width, anchor.right + 9, anchor.left - width - 9, leftEdge, rightEdge];
  const ys = [anchor.bottom + 9, anchor.top - height - 9, middle, topEdge, bottomEdge];
  let best;
  for (const x of xs) for (const y of ys) {
    const left = Math.max(leftEdge, Math.min(rightEdge, x));
    const top = Math.max(topEdge, Math.min(bottomEdge, y));
    const area = box => coveredArea(box, left, top, width, height);
    const cost = Math.hypot(left-center, top-middle)
      + 100 * obstacles.reduce((sum, box) => sum + area(box), 0)
      + marks.reduce((sum, box) => sum + area(box), 0);
    if (!best || cost < best.cost) best = {left, top, cost};
  }
  return best;
}

// A floating dock owns the bottom of the phone or the right of the tablet.
// Keep the action buttons inside the uncovered area even on a crowded board.
export function wheelViewport(stage, dock, footer) {
  const view = {width:stage.width, height:stage.height};
  if (dock?.width && dock.height && dock.left < stage.right && dock.top < stage.bottom) {
    if (dock.left <= stage.left && dock.top > stage.top) view.height = dock.top - stage.top;
    else if (dock.left > stage.left) view.width = dock.left - stage.left;
  }
  if (footer?.width && footer.height && stage.height > stage.width && footer.top > stage.top) {
    view.height = Math.min(view.height, footer.top - stage.top);
  }
  return view;
}

export function actionWheelPosition(stage, anchor, board, obstacles, width, height, margin, stops = [], {pad = false} = {}) {
  const gap = 16;
  const centeredX = (anchor.left + anchor.right - width) / 2;
  const centeredY = (anchor.top + anchor.bottom - height) / 2;
  let best;
  let bestCost = Infinity;
  function consider(x, y, maxDistance = Infinity) {
    const left = Math.max(margin, Math.min(x, stage.width - width - margin));
    const top = Math.max(margin, Math.min(y, stage.height - height - margin));
    const dx = Math.max(0, left - anchor.right, anchor.left - left - width);
    const dy = Math.max(0, top - anchor.bottom, anchor.top - top - height);
    const distance = Math.hypot(dx, dy);
    if (distance > maxDistance) return;
    const area = box => coveredArea(box, left, top, width, height);
    const occupied = obstacles.reduce((sum, box) => sum + area(box), 0);
    const coveredStops = stops.reduce((sum, box) => sum + area(box), 0);
    // Keep the actor and other pieces visible. Compare travel and movement
    // preview in pixels, so a large highlighted area can't dominate at zoom.
    const offset = Math.min(Math.abs(left - centeredX), Math.abs(top - centeredY));
    const cost = area(anchor) * 1000 + occupied * 10 + Math.sqrt(coveredStops) * (pad ? 5 : 1)
      + Math.abs(distance - gap) + offset / 4;
    if (cost < bestCost) {
      best = {left, top, overlap:area(anchor) + occupied + coveredStops};
      bestCost = cost;
    }
  }

  // On a phone use the nearer clear strip, flush with the board edge.
  if (stage.height > stage.width && board) {
    if (board.top >= height + 2 * margin) consider(centeredX, board.top - height - margin, stage.height / 3);
    if (board.bottom + height + 2 * margin <= stage.height) consider(centeredX, board.bottom + margin, stage.height / 3);
    if (best?.overlap === 0) return best;
  }

  // Slide along each side to clear neighbours without leaving the unit.
  const sides = [anchor.right + gap, anchor.left - width - gap];
  const rows = [anchor.bottom + gap, anchor.top - height - 24];
  for (const x of sides) {
    consider(x, centeredY);
    consider(x, anchor.top);
    consider(x, anchor.bottom - height);
  }
  for (const y of rows) {
    consider(centeredX, y);
    consider(anchor.left, y);
    consider(anchor.right - width, y);
  }
  if (best.overlap) {
    for (const x of sides) for (const y of rows) consider(x, y);
  }
  if (pad && best.overlap) {
    // A direction pad stays open during play. Slide it just beyond the
    // selectable area before considering a more distant free margin.
    const xs = [centeredX, ...sides, margin, stage.width - width - margin];
    const ys = [centeredY, ...rows, margin, stage.height - height - margin];
    if (stops.length) {
      xs.push(Math.max(...stops.map(r => r.right)) + 8, Math.min(...stops.map(r => r.left)) - width - 8);
      ys.push(Math.max(...stops.map(r => r.bottom)) + 8, Math.min(...stops.map(r => r.top)) - height - 8);
    }
    for (const x of xs) for (const y of ys) consider(x, y);
    return best;
  }
  if (stops.length && best.overlap) {
    // Never leave a menu-sized gap just to expose more movement stops.
    const limit = Math.min(width, height);
    consider(Math.max(...stops.map(r => r.right)) + 12, centeredY, limit);
    consider(Math.min(...stops.map(r => r.left)) - width - 12, centeredY, limit);
    consider(centeredX, Math.max(...stops.map(r => r.bottom)) + 12, limit);
    consider(centeredX, Math.min(...stops.map(r => r.top)) - height - 12, limit);
  }
  return best;
}
