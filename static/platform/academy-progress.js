import { state } from '../core/state.js';

// Ordered curriculum. Never use the display order as a saved lesson ID.
export const courses = [
  ["first_duel","初次交锋","指挥洁拉，走进射程，用光墙挡下魔战士的普攻。","3 分钟"],
  ["actions","一回合能做多少事？","只剩 4 魔，能打掉 0.75 血吗？","2 分钟"],
  ["aim","攻击与范围","调整站位，试试让穿刺同时命中两个敌人。","2 分钟"],
  ["defense","如何活下来？","选择护盾、回避和震开，观察攻击落在哪里。","3 分钟"],
  ["support","并肩作战","读懂顺序，留出魔力保护队友。","3 分钟"],
  ["graduate","初试身手","面对陌生武将，读懂关键特性，自己找到解法。","挑战"],
  ["stealth","看不见的敌人","隐身与反隐"],
  ["immunity","不一样的免疫","物免、魔免与无敌"],
  ["grow","巨人的脚步","魔力点与巨大化"],
  ["giant","巨大的代价","大型单位与多格命中"],
  ["mount","人马一体","坐骑与骑手"],
  ["possession","寄生与附身","同格单位与受体"],
  ["copy","真假难辨","分身与完整复制"],
  ["summon","召唤师","召唤物与落位"],
  ["revive","死而复生","复活与延后回场"],
  ["counters","魔力之外","积累与花费点数"],
  ["borrow","借来的力量","使用敌人的能力"],
  ["control","夺取控制","控制权变化"],
  ["weather","天地变色","天气与属性"],
  ["equip","圣剑的主人","装备与目标限制"],
  ["final_round","最后一轮","30 轮判胜"],
  ["bp","BP 禁选","练习标准禁选和沙盒预算，选好阵容再接管。"],
  ["autochess","自走棋","亲手招募、强化和布阵，算一算下一轮收益。"],
];
export const courseById = id => courses.find(item => item[0] === id);
export const accountKey = () => String(state.authUser?.user_id ?? state.authUser?.id ?? state.authUser?.username ?? "guest");
export const lessonRoomKey = () => "wujiang-lesson-room:" + accountKey();
export const academyKey = () => "wujiang-academy-v1:" + accountKey();
const memory = new Map();
export function readProgress() {
  let data = memory.get(academyKey());
  try { data = JSON.parse(localStorage.getItem(academyKey()) || "null") ?? data; } catch {}
  return {
    done: Array.isArray(data?.done) ? data.done.filter(id => courseById(id)) : [],
    seen: Array.isArray(data?.seen) ? data.seen : [],
    hints: data?.hints !== false,
  };
}
export function updateProgress(edit) {
  const data = readProgress();
  edit(data);
  memory.set(academyKey(),data);
  try { localStorage.setItem(academyKey(),JSON.stringify(data)); } catch {}
  return data;
}
export function markCompleted(id) {
  if (courseById(id)) updateProgress(data => {
    if (!data.done.includes(id)) data.done.push(id);
  });
}

