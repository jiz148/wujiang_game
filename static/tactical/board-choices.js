// Decisions requested during resolution keep their original server option strings.
const positionKinds = new Set([
  "required_placement", "optional_placement", "formation", "end_dash", "electronic_teleport",
]);
const declineLabels = {
  optional_placement: "放弃本次选择",
  end_dash: "原地结束回合",
  electronic_teleport: "保持位置",
};

export function isBoardChoice(prompt) {
  // Other prompts can also contain numeric pairs, for example direction vectors.
  return positionKinds.has(prompt?.kind)
    || (prompt?.kind === "required_option_selection" && prompt.choice_context?.board_cells === true);
}

export function boardChoice(prompt) {
  if (!isBoardChoice(prompt)) return null;
  const cells = new Map();
  const buttons = [];
  const context = prompt.choice_context || {};
  const labels = context.option_labels || {};
  for (const value of prompt.options || []) {
    if (typeof value !== "string" || !value) continue;
    const split = value.lastIndexOf("@");
    const key = value.slice(split + 1);
    if (!/^\d+,\d+$/.test(key)) {
      buttons.push({ value, name: labels[value] || value });
      continue;
    }
    if (!cells.has(key)) cells.set(key, []);
    cells.get(key).push({ value, unitId: split < 0 ? null : value.slice(0, split), label: labels[value] });
  }
  const decline = declineLabels[prompt.kind];
  if (decline) buttons.push({ value: "decline", name: decline });
  return { cells, buttons, path: context.route_cells || context.selected_cells || [],
    title: prompt.action_name || "选择格子", origin: context.step_origin };
}

export function boardChoiceHint(prompt) {
  return prompt.choice_context?.route_cells
    ? "点击高亮格走下一步，走完后结算沿途伤害。"
    : "直接点击棋盘上的高亮格。";
}
