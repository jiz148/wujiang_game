// Only read the current response and its public preview. Recompute on every
// selection so undo, a different pick order and checkpoint retries all work.
import { state } from '../core/state.js';
import { bundleFor, unitById } from '../core/net.js';

const steps = {
  reaction: ["light_wall", "看「光墙」说明，花 1 魔抵挡普攻，不挡会掉半血。", "看预计顺序，光墙先于普攻生效。"],
  protect: ["protection", "读「保护」说明，只给自己两层盾，持续到回合结束。", "看预计顺序，保护先于普攻生效，无需选人。"],
  dodge: ["evasion", "看连锁框的龙息目标，再读「回避」能走几格。", "看落点的 ✓，这一步能走出龙息范围。"],
  repel: ["knockback", "读「震开」说明，先得一层盾，再推开身边的单位。", "看预计顺序，推开敌人后仍要靠盾挡普攻。"],
  store: ["knockback", "看连锁框的目标，岩石兵被普攻锁定就加 2 魔力点。", "读「震开」说明，先加盾。挡住普攻也能保留点数。"],
  support: ["light_wall", "看普攻箭头指向谁，再读「光墙」能保护哪些人。", "看已选目标，光墙会先替盖泽尔加一层临时盾。"],
  together: ["light_wall", "看龙息的两名目标，再读「光墙」每人要花多少魔。", "看连锁框底部，已选两人，共花 2 魔。"],
};

function visible(element) {
  return element?.getClientRects().length > 0;
}

function guide(target, look, click) {
  return visible(target) && !target.disabled ? {look, click, targets:[target]} : null;
}

function boardCell(position) {
  return position && document.querySelector(`#board .cell[data-x="${position.x}"][data-y="${position.y}"]`);
}

function chooseShield(id, actor, preview, done) {
  const picked = state.stagedPayload?.targetUnitIds || [];
  const remaining = preview.target_unit_ids.filter(uid => !picked.includes(uid));
  // In the two-target exercise the game enables submission after one pick,
  // but the exercise is only solved once both allies have a shield.
  if (!remaining.length) return done();
  const next = remaining.includes(actor.id) ? actor : unitById(remaining[0]);
  if (!next) return null;
  const cell = boardCell(next.position);
  if (id === "reaction") return guide(cell, "看棋盘，魔战士正在攻击红方洁拉。", "点红方洁拉，给自己加盾。");
  if (id === "support") return guide(cell, "看棋盘上盖泽尔的血环，只剩半血了。", "点洁拉右边的红方队友盖泽尔。");
  const look = picked.length ? "已选 1 人，先别确认，还有一人需要护盾。" : "看棋盘上挨在一起的两名红方武将。";
  return guide(cell, look, next === actor ? "点红方洁拉。" : "点洁拉下方的拉克艾鲁。");
}

function chooseEscape(actor, preview, done) {
  const dest = state.stagedPayload?.chainTarget;
  const safe = preview.outside_cells;
  if (safe.some(p => p.x === dest?.x && p.y === dest?.y)) return done();
  const left = safe.find(p => p.x === actor.position.x - 1 && p.y === actor.position.y);
  const hint = guide(boardCell(left || safe[0]),
    dest ? "刚选的格子仍在龙息范围内，换到 ✓ 格。" : "看上衫周围，✓ 能躲开，! 仍在龙息范围内。",
    left ? "点上衫左边一格的 ✓。" : "点高亮的 ✓ 格。");
  if (hint && dest) hint.correction = true;
  return hint;
}

export function chainCoach(lesson) {
  const id = lesson?.step_id;
  const actorId = state.battle?.pending_chain?.current_unit_id;
  if (!steps[id] || !actorId || state.battleSubmitting) return null;
  const panel = document.getElementById("chain-response");
  if (!visible(panel) || panel.classList.contains("is-waiting")) return null;
  const close = document.getElementById("close-unit-details");
  const back = visible(close) ? close : panel.querySelector(".cr-back");
  if (visible(back)) return guide(back, "看完武将的技能和状态，再回到连锁框。", "点「返回连锁」。");
  const order = panel.querySelector('.cr-sequence[aria-expanded="true"]');
  if (visible(order)) return guide(order, "看结算顺序，先处理上方的行动。", "点「返回技能」。");

  const [code, look, check] = steps[id];
  const action = bundleFor(actorId)?.reactions?.actions?.find(a => a.action_code === code);
  const pick = panel.querySelector(`.cr-pick[data-reaction="${code}"]`);
  if (!action || !visible(pick)) return null;
  if (state.selectedActionCode !== code) {
    const skip = document.getElementById("skip-chain");
    const optional = lesson.step.allowed.includes("chain_skip") && visible(skip) && !skip.disabled;
    const click = optional ? "点「光墙」，也可点「本次不响应」。" : `点连锁框里的「${action.action_name}」。`;
    return guide(pick, look, click);
  }

  const actor = unitById(actorId);
  const confirm = document.getElementById("chain-confirm");
  const done = () => guide(confirm, check, `点连锁框底部的「${confirm.textContent}」。`);
  if (code === "light_wall") return chooseShield(id, actor, action.preview, done);
  if (code === "evasion") return chooseEscape(actor, action.preview, done);
  return done();
}
