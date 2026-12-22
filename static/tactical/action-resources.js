// An available action can use a different pool from the one its name implies.
// Only quote the published allowance, never an estimate based on mana.
export function actionAllowance(action, actor, attacksLeft) {
  const count = n => Number.isInteger(n) && n > 0 ? `余 ${n} 次` : "";
  if (action.kind === "move") {
    const left = actor?.normal_move_actions_per_turn - actor?.normal_move_actions_used;
    // For split movement the engine enforces distance instead of the action
    // counter. Some of these units still report a nominal maximum of one.
    const split = actor?.traits?.some(t => ["任意时机移动", "没有移动次数限制", "电子翼连续移动", "以魔代步"].includes(t.name))
      || actor?.statuses?.some(s => s.name === "固有结界")
      || actor?.normal_move_actions_per_turn >= 1000000
      || (action.available && left <= 0);
    const steps = action.preview?.selection?.max_steps;
    if (split) return Number.isFinite(steps) && steps > 0 ? `余 ${steps} 步` : "";
    return count(left);
  }
  if (action.kind === "attack") {
    // A free attack can remain available after ordinary attacks run out.
    if ((action.attack_use_cost ?? action.attack_payload?.attack_cost) === 0) return "";
    return count(attacksLeft ?? (actor?.attacks_per_turn - actor?.attacks_used));
  }
  if (action.kind !== "skill") return "";
  const limits = [];
  if (action.max_uses_per_battle != null && Number.isFinite(action.uses_this_battle)) {
    limits.push({scope:"本场", left:action.max_uses_per_battle + (action.additional_battle_uses ?? 0) - action.uses_this_battle});
  }
  if (Number.isFinite(action.window_remaining_uses)) {
    limits.push({scope:"", left:action.window_remaining_uses});
  }
  // Free and paid casts in a choice pattern can consume separate counters.
  const choice = action.preview?.selection;
  const separate = choice?.mode === "choice_pattern" && choice.choices?.some(c => c.code === "free" || c.code === "paid");
  if (!separate && !action.extra_turn_uses_available && action.max_uses_per_turn != null && Number.isFinite(action.uses_this_turn)) {
    limits.push({scope:"", left:action.max_uses_per_turn - action.uses_this_turn});
  }
  // Show the tightest applicable cap. The panel retains the full limits.
  const first = limits.sort((a, b) => a.left - b.left)[0];
  const label = count(first?.left);
  return label ? first.scope + label : "";
}
