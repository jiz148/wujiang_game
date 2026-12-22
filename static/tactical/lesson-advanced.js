import { state } from '../core/state.js';

const at = (x, y) => ({ x, y });
const same = (a, b) => a.x === b.x && a.y === b.y;

// A different copy or summon placement changes which cells are still free.
function placement(code) {
  const active = state.battle?.active_units || [];
  const actionOf = unit => unit?.actions?.actions?.find(action => action.code === code);
  const action = actionOf(active.find(unit => unit.unit_id === state.selectedUnitId))
    || active.map(actionOf).find(Boolean);
  const chosen = state.selectedActionCode === code ? state.stagedPayload?.cells || [] : [];
  const open = (action?.preview?.cells || []).filter(cell => !chosen.some(pos => same(cell, pos)));
  return { open, chosen, uses: action?.uses_this_turn || 0 };
}

export function advancedCoach(lesson) {
  const step = lesson?.step;
  const code = step?.allowed?.[0];
  const tip = (look, aim = "", cells = step.cell ? [step.cell] : []) => ({ code, look, aim, cells });

  switch (step?.id) {
    case "hide":
      return tip("读「隐身」最后一句，记住哪两种动作会让你现形。");
    case "reveal":
      return tip("看红衣头顶的隐身标记，放「蓄力」后再看一次。");
    case "detect":
      return tip("式的特性1让己方能选中隐身的敌人。", "点式右边带隐身标记的红衣。");
    case "test_magic":
      return tip("比较两人特性，上方猎手魔免，下方天使物免。", "按住天使拖到右上邻格，框住两人。", [step.cell, at(6, 3)]);
    case "test_attack":
      return tip("对比两人的血环，龙息只伤到了下方的天使。", "点上方的猎手，试试魔免能否挡普攻。");
    case "dive":
      return tip("读「钻地」前两句，前两次本人回合末怎么移动？");
    case "grow":
      return tip("读「巨大化」的消耗，再看岩石兵的 2 魔力点。", "点岩石兵右下邻格，预览新占地。", [at(4, 5)]);
    case "large_move": {
      // Point to the newly occupied strip, not the anchor under the old body.
      const body = state.battle?.units?.find(unit => unit.occupied_cells?.length > 1)?.occupied_cells;
      const cells = body ? [at(Math.max(...body.map(c => c.x)) + 1, Math.min(...body.map(c => c.y)))] : [];
      return tip("看岩石兵占的四格，移动时整块身体都要能通过。", "点右上角外右侧一格，左上参照格共走两步。", cells);
    }
    case "many_cells":
      return tip("看护卫的特性4，找「最高受到2格伤害」。", "从护卫左上角拖到中心，框住四格。", [at(5, 4), at(6, 5)]);
    case "ride":
      return tip("看上方同格的两个单位，坐骑移动会带着骑手。", "点马右边的空格，看骑士会不会跟上。", [at(4, 4)]);
    case "dismount": {
      const rider = state.battle?.units?.find(unit => unit.mounted_on_unit_id);
      const p = rider?.position;
      return tip("看上方谁被选中了。这次由骑手自己走。", "点骑士右边的空格，走出坐骑占地。", p ? [at(p.x + 1, p.y)] : []);
    }
    case "bind":
      return tip("读「捆绑」的期限，点「演示」看解除位置。", "点蓝方魔战士，附身后查看同格两人。");
    case "clone":
      return tip("读「分裂」的次数，复制体能独立行动和用魔。", "点龙骑右边的空格，放下复制体。", [at(4, 4)]);
    case "split": {
      const { open, chosen } = placement(code);
      const left = Math.max(0, 3 - chosen.length);
      return tip("读「分身」的登场限制，比较它和复制体的区别。", left ? `再点 ${left} 个亮起的空格，每格放一个分身。` : "已选三格，核对分身的位置。", open.slice(0, left));
    }
    case "summon_three": {
      const { open, uses } = placement(code);
      return {...tip(`看「报信乌鸦」的费用，本回合还可免费召唤 ${3 - uses} 次。`, `点身边空格，召唤第 ${uses + 1} 只乌鸦。`, open.slice(0, 1)), repeat:uses>0};
    }
    case "summon_paid":
      return {...tip("再看「报信乌鸦」费用，第四只要花 0.5 魔。", "再点一处空格，留意魔力和上方行动顺序。", placement(code).open.slice(0, 1)), repeat:true};
    case "destroy":
      return tip("读银角的特性1，被技能击破后何时回场？", "点银角，检查穿刺是否延伸到他右边。", [step.cell, at(6, 4)]);
    case "return":
      return tip("留意银角回场的位置，再看他还剩多少魔。");
    case "charge":
      return tip("看红衣的魔和魔力点，读「蓄力」会增加哪一项。");
    case "spend":
      return tip("读「致命之弓」，花 1 魔，按魔力点定攻并清零。", "先选「东」，再点红衣右边第一格。");
    case "eye":
      return tip("读「天眼」，借来的特性能用几个自己的回合？", "点右边的火葬者，查看可借的特性。");
    case "trait":
      return tip("悬停或长按候选特性读效果，再点想借的那一项。");
    case "take":
      return tip("读「操纵」的期限和范围，控制权会变，顺位不变。", "点离你较近的蓝方魔战士。");
    case "yield_control":
      return tip("看顶部「下一位」，观察魔战士将由谁操作。");
    case "controlled_move":
      return tip("看顶部当前行动者，你现在可以指挥魔战士。", "点魔战士正上方的空格。", [at(5, 3)]);
    case "snow":
      return tip("读「大雪崩」，对比冰武将和非冰武将受到的影响。");
    case "snow_move":
      return tip("看雪巨人的速，加速后一次能走 5 格。", "点火葬者左边一格，检查五格路线。");
    case "forge":
      return tip("读「圣剑。阿瓦隆」，先在纹章身旁召出剑。", "点纹章和军神之间的空格。");
    case "equip_wait":
      return tip("看两人中间的圣剑，登场当轮还不能行动。");
    case "equip_ally":
      return tip("看军神的详情，确认职业是剑士，记住当前的守。");
    case "sword":
      return tip("读「装备」要求的职业，再看右边军神的职业。", "点右边的军神。上衫，再看他的守。", [at(5, 4)]);
    case "outnumber":
      return tip("看左上角「第 30/30 轮」，判胜时召唤物也算。", "点信鸦右边的空格，把人数变成 2 比 1。", [at(4, 4)]);
    case "round_end":
      return tip("数棋盘上双方的单位，等对方行动完再核对结果。");
    default:
      return null;
  }
}
