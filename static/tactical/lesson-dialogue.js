import { lessonOutcome } from './lesson-outcomes.js';

// The prompt belongs to the current position. Only the separate receipt
// below may refer to an exercise that has already been replaced.
const cues = {
  select_unit:"先找**金框**里的洁拉。外圈是血，圈满就是 1 血。下方的蓝点是魔。",
  move:"魔战士在 5 格外。洁拉的**范**是射程，只有 3。靠近两格试试。",
  basic_attack:"现在相隔 **3 格**，够得着了。这次普攻只选一个人，点中就会发起攻击。",
  end_turn:"**0.5 血就是半圈**。守比攻每高 1，基础伤害再减半。普攻次数下回合恢复。",
  reaction:"攻击**还没结算**。速度决定能否接招，光墙能先于这次普攻生效。也可以不响应，承受半血伤害。",
  finish:"魔战士只剩半血。试试龙息，先框选再确认。也可以用刚恢复的普攻收尾。",
  combo:"雪巨人还剩 **0.75 血**。洁拉攻 3 对守 4，每击 0.25。用 4 魔凑出三击吧。",
  speed:"让火葬者用**神速**。猜一猜，它增加的是移动距离，还是移动次数？",
  approach:"试试点 **5 格外**的终点，看看路线会怎么走。",
  pierce:"想一击打中两人？把穿刺的两格排成横线。点第一格后也能用**方向箭头**调整。",
  area:"换洁拉试试。用 **2×2 龙息**框住两名蓝方，别碰到下方的红方队友。",
  harden:"先把魔战士的**守**提高，再看同样的普攻会扣多少血。",
  yield:"点开状态，看看**变硬**能维持多久。至少留 1 魔给保护。",
  protect:"普攻还没落下。**保护**费 1 魔，加两层盾，剩下的盾到当前回合末消失。",
  jump:"现在操作**军神。上衫**。飞跃能跨过队友，找一处直线 3 格外的落点。",
  jump_end:"先看上方的**下一位**。洁拉会用龙息，留意四格受击区。",
  dodge:"**✓** 能离开这次龙息，**!** 可以走却仍会被打中。回避花 0.5 魔，恰好走 1 格。",
  repel:"换火葬者。**震开**花 1 魔，先加盾再推人。猜猜这一剑会不会落空？",
  position:"洁拉的光墙要够得着队友，还要和他在横、竖或斜线上。先站到盖泽尔左侧。",
  wait:"看上方行动顺序。轮到敌人出手时，洁拉仍能**响应**。",
  support:"先看攻击箭头。**盖泽尔**只剩半血，这次用光墙保护他。",
  together:"换一组目标。龙息覆盖了两人，**每人花 1 魔**，两人都要选中。",
  first_strike:"先读盲人剑士的**特性6**。上衫如果完全躲开，剑士还能普攻吗？",
  chase:"剑士的速是 0，仍能**每格花 1 魔**追击。贴近后再试一次普攻。",
  investigate:"现在由**火葬者对艾莉**。先看艾莉的特性1，再决定要不要用主动技能。",
  hide:"观察红衣的状态。你能看见自己的棋子，对面也能看见吗？点「演示」比较视角。",
  reveal:"现在试试**蓄力**。它不攻击，也算使用技能。留意隐身标记。",
  detect:"这次换你操作式。读一读式的**特性1**，试试直接选中隐身的红衣。",
  test_magic:"同一口龙息，同时覆盖魔免猎手和物免天使。猜猜谁会掉血？",
  test_attack:"换成**普攻**再打猎手，比较两种攻击的结果。",
  dive:"换钢钻甲的人形鼠。**钻地**会获得无敌。完成后用「演示」看前两回合和第三回合的区别。",
  store:"看，攻击还没打中！岩石兵一**被锁定**就拿到 **2 魔力点**，即使挡住也能保留。",
  grow:"用这 **2 魔力点**巨大化。看清蓝色的魔有没有减少。",
  large_move:"移动看**参照格**。从身体左上格算，到右边缘外第一格要走两步，整块身体一起移。",
  many_cells:"龙息能覆盖山岗护卫的四格。先读护卫的**特性4**，猜猜有几格会计入伤害？",
  ride:"骑士已在僵尸马占地内。先移动**坐骑**，留意骑士自己的移动次数。",
  dismount:"换**恶灵骑士**自己走。走出坐骑轮廓才会下马。",
  bind:"用捆绑附在魔战士身上。看同格的两个名字，再用「演示」比较附身与解除。",
  clone:"先用**分裂**，看本体和完整复制体的魔。再用分身比较两者。",
  split:"这次让本体花 **1.5 魔**放三个普通分身。记住本体的位置，再看随机换位。",
  summon_three:"连续把**报信乌鸦**放到身边空格。第一只落地后，就可以直接再点技能。",
  summon_paid:"再召一只试试。这次收费，看看上方有没有多出一个独立回合。",
  destroy:"先看银角的**特性1**。用穿刺击破他，留意对面还有谁在场。",
  return:"现在是银角的敌方回合。结束回合，比较他回场后的血、魔和位置。",
  charge:"蓝色的**魔**用来施法，**魔力点**另算。每回合能蓄力一次，看看哪一项变了。",
  spend:"先选东，再选右侧起始格。致命之弓用点数定攻，攻还要和守比较。",
  eye:"用天眼先选**火葬者**。借到的是特性，对方仍保留原特性。",
  trait:"查看每项效果再挑一个。按小十郎**自己的回合末**倒计时，共两次。",
  take:"花 **1 魔**操纵魔战士，记住他现在的顺位。接下来比较阵营和行动顺序。",
  yield_control:"看顶部。魔战士改属红方，仍在原来的位置排队。",
  controlled_move:"现在红方指挥魔战士。活动区以**操纵者**为中心，横竖各向外 4 格。",
  snow:"使用**大雪崩**，对照雪巨人和火葬者的速度与禁移标记。",
  snow_move:"冰属性的雪巨人**速 3＋2＝5**。火葬者不属冰，不能移动和用主动技能。",
  forge:"**纹章**是召唤者。先选相邻空格，让阿瓦隆作为独立单位登场。",
  equip_wait:"圣剑本轮不能行动。等到**下一轮纹章的回合**，就可以指挥它。",
  equip_ally:"现在轮到上衫，记住他的**守是 2**。结束回合，再选圣剑。",
  sword:"现在是纹章的回合。先点**阿瓦隆**，再给右边的上衫装备。左边纹章也是剑士，本题指定上衫。",
  outnumber:"**第 30 轮末**比较在场单位数。双方各一，试试用超级信鸦召一只报信乌鸦。",
  round_end:"本次对方也会结束回合，整轮随即结束。点「判胜规则」查看哪些单位计数。",
};

function prompt(lesson,battle) {
  const {step_id:id,step} = lesson;
  if (step.instruction.includes("点重试") || lesson.completed_at) return step.instruction;
  const actor = battle.units.find(u=>u.player_id===1);
  if (id==="combo" && (actor?.attacks_used || actor?.mana < 4)) {
    const hp = battle.units.find(u=>u.player_id===2)?.hp;
    const next = !actor.mana ? "**普攻不用魔**，还有一次！" :
      actor.attacks_used ? "普攻用过了，龙息还能接上。" : "龙息还能喷一次，普攻也在。";
    return `雪巨人剩 **${hp} 血**，洁拉剩 **${actor.mana} 魔**。${next}`;
  }
  if (id==="chase" && actor?.moved_this_turn) return step.instruction;
  if (id==="investigate" && actor?.moved_this_turn) return "普通移动不触发免伤。趁还没用主动技能，试试普攻。";
  return cues[id] || step.instruction;
}

let previous;
export function readLessonTurn(room,battle) {
  const lesson = room?.tutorial;
  if (!lesson?.lesson_id || !battle) {
    previous = null;
    return null;
  }
  const run = [room.room_id, lesson.lesson_id, lesson.started_at, lesson.retry_count].join("/");
  const key = [run,lesson.step_id,lesson.completed_at,room.input_version,battle.visual_events?.at(-1)?.id].join("/");
  if (previous?.key === key) return previous;
  const outcome = previous?.run === run ? lessonOutcome(previous,{lesson,battle}) : "";
  const coach = prompt(lesson,battle);
  previous = {run,key,lesson,battle,outcome,coach};
  return previous;
}

// Use the space beside the board only while it is actually clear. The HUD
// height stays fixed when the camera moves or an action menu opens.
export function layoutLessonDialogue(guide) {
  const board = document.getElementById("board");
  const header = guide.closest("#lesson-guide");
  if (!board || !header || guide.hidden) return;
  const rect = header.getBoundingClientRect();
  const right = rect.left + 306;
  const top = rect.bottom + 10;
  let clear = rect.width > 960 && window.innerHeight - top > 240 && board.getBoundingClientRect().left > right;
  if (clear) {
    const menus = document.querySelectorAll("#action-wheel, #chain-response, #selection-tools, #hover-card:not(.is-empty), #attack-preview, #battle-right-rail");
    for (const node of menus) {
      const box = node.getBoundingClientRect();
      if (box.width && box.height && box.left < right && box.right > rect.left && box.top < top+220 && box.bottom > top) {
        clear = false;
        break;
      }
    }
  }
  guide.classList.toggle("is-aside",clear);
}


