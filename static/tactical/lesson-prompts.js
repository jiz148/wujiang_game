// A suggested route through the existing exercises. Only the game decides
// which actions are legal and whether a step is complete.
const at = (x, y) => ({ x, y });
const hit = (cells, x, y) => cells.some(c => c.x === x && c.y === y);

export function basicCoach(lesson, actor, selected) {
  const step = lesson.step;
  const tip = (code, look, aim = "", cells = step.cell ? [step.cell] : []) => ({code, look, aim, cells});
  switch (step.id) {
    case "select_unit":
      return tip("", "外圈是血，整圈代表满血。棋子下每个蓝点是 1 魔。", "点红方洁拉，打开行动按钮。");
    case "move":
      return tip("move", "看洁拉和蓝棋之间的距离。相隔 5 格，洁拉的范只有 3。", "点洁拉右边第 2 格，自动画出路线。");
    case "basic_attack":
      return tip("attack", selected ? "洁拉攻 3，对方守 3。攻守相等，基础伤害是 0.5 血。" : "相隔 3 格，正好够得着。这回合还能普攻 1 次。", "点右边的蓝方魔战士，观察他的血环。");
    case "end_turn":
      return tip("end_turn", "魔战士只剩半圈血。普攻 1 → 0 次，按钮收起。下个回合恢复。");
    case "finish":
      return selected === "attack"
        ? tip("attack", "看魔战士剩余的半圈血，普攻也能击败他。", "点洁拉右边的魔战士。")
        : tip("remote_dragon_breath", (actor?.hp === 1 ? "光墙挡住了普攻。" : "没用光墙，掉了半血。") + "读龙息说明，2 魔覆盖 2×2。", "按住魔战士，向右下拖一格。", [at(5,3), at(6,4)]);
    case "combo": {
      const skill = actor?.skills?.find(s => s.code === "remote_dragon_breath");
      const left = skill && skill.max_uses_per_turn - skill.uses_this_turn;
      const magic = selected ? selected !== "attack" : left > 0 && actor.mana >= skill.mana_cost;
      const count = skill && `龙息每回合最多 ${skill.max_uses_per_turn} 次，还剩 ${left} 次。现在有 ${actor.mana} 魔。`;
      return magic
        ? tip("remote_dragon_breath", selected ? "洁拉攻 3，雪巨人守 4。守高 1，伤害从半血减到 0.25 血。" : count, "按住雪巨人，向右下拖一格。", [at(5,3), at(6,4)])
        : tip("attack", left === 0 && !selected ? "龙息已用完，按钮收起。普攻单独计次，0 魔也能用。" : "雪巨人守 4，比攻 3 高 1，基础伤害是 0.25 血。", "点蓝方雪巨人，看他的血环缩短。");
    }
    case "speed":
      return tip("shensu", "读「神速」说明，找出它增加的是哪一次移动。");
    case "approach":
      return tip("move", "看火葬者的神速标记。这次能走 5 格，仍只能移动一次。", "点雪巨人左边的空格。");
    case "pierce":
      return tip("pierce", "读「穿刺」说明，找出起点和两格的排列方式。", "按住雪巨人，向右拖到吟游诗人。", [at(7,4), at(8,4)]);
    case "area":
      return tip("remote_dragon_breath", "读龙息的 2×2 范围。两名蓝棋在同一排，红棋在下方。", "按住雪巨人向右上拖一格，避开红棋。", [at(5,4), at(6,3)]);
    case "harden":
      return tip("harden", "读「变硬」加的是哪项能力。使用后，守从 3 变成 4。");
    case "yield":
      return tip("end_turn", "看魔战士头顶的变硬标记。留 1 魔，等敌人出手再防守。");
    case "jump":
      return tip("fly_leap", "读「飞跃」的距离限制。花 1 魔，直线走满 3 格，可穿人。", "点上衫右边第 3 格，越过队友。");
    case "jump_end":
      return tip("end_turn", "看上方「下一位」，洁拉即将施放龙息。");
    case "position":
      return tip("move", "看红方半血的盖泽尔。光墙需要和他在横、竖或斜线上。", "点盖泽尔左边的空格，站在同一排。");
    case "wait":
      return tip("end_turn", "看顶部「下一位」，轮到魔战士攻击，留魔保护盖泽尔。");
    case "first_strike":
      return tip("attack", "看「普攻」剩余次数，留意上衫回避之后的变化。", "点剑士右边的上衫，查看八格预览。", [at(5,4)]);
    case "chase":
    case "investigate": {
      const chase = step.id === "chase";
      const pos = actor?.position;
      const close = pos && Math.max(Math.abs(pos.x - 6), Math.abs(pos.y - 4)) <= (chase ? 1 : 2);
      const move = selected ? selected === "move" : !close;
      if (!move) return tip("attack", chase ? "回避让剑士的普攻次数恢复。现在已贴身。" : "看艾莉的位置。这次先普攻，别用主动技能。",
        chase ? "点蓝方上衫。" : "点蓝方艾莉。", [at(6,4)]);
      return chase
        ? tip("move", "看普攻次数，回避后又有 1 次。剑士每走一格花 1 魔。", "点上衫左边一格，追上他。", [at(5,4)])
        : tip("move", "艾莉能防住用过主动技能的攻击者。普通移动不算技能。", "点火葬者右边第 2 格。", [at(4,4)]);
    }
    default: return null;
  }
}

// Check the actual coverage, not how the player dragged the rectangle.
export function coverageHint(step, cells) {
  switch (step) {
    case "area":
      if (hit(cells,5,5)) return "会误伤下方魔战士。把范围移到敌人上方。";
      if (!hit(cells,5,4)) return "还没选中左边的雪巨人。";
      if (!hit(cells,6,4)) return "还没选中右边的吟游诗人。";
      break;
    case "finish":
    case "combo":
      if (!hit(cells,5,3)) return "蓝方目标还在范围外。";
      break;
    case "pierce":
      if (!hit(cells,7,4) || !hit(cells,8,4)) return "让穿刺沿同一排穿过两名蓝棋。";
      break;
    case "destroy":
      if (!hit(cells,5,4)) return "银角还在穿刺的范围外。";
      break;
    case "forge":
      if (!hit(cells,4,4)) return "剑要放在两名红方武将之间。";
      break;
    case "test_magic":
      if (!hit(cells,5,3) || !hit(cells,5,4)) return "需要同时框住上下两名蓝棋。";
      break;
    case "many_cells":
      if (cells.some(c => c.x < 5 || c.x > 7 || c.y < 4 || c.y > 6)) return "还有格子在护卫身体外，四格都要命中。";
  }
  return "";
}
