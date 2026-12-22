// Read-only illustrations for the second half of the battle exercises. A page
// labelled 本局 uses the public snapshot. Examples never advance the live match.
import { traitReadout } from './trait-text.js';

function row(width, ...units) {
  return {width, height:1, cells:units.map(([x,label,team]) => ({x,y:0,label,team}))};
}

function quiz(question, ...choices) {
  return {question, options:choices.map(([text,correct,feedback]) => ({text,correct,feedback}))};
}

function revive(battle) {
  const silver = battle.units.find(u => u.hero_code === "excel_r108");
  const now = silver?.position
    ? `本局银角在第 ${silver.position.y+1} 行、第 ${silver.position.x+1} 列，**血 ${silver.hp}，魔 ${silver.mana}**。`
    : "银角已离场。等红方回合结束，再看他的血和魔。";
  const ally = [4,"魔战士","blue"];
  const caster = [0,"火葬者","red"];
  return {title:"银角什么时候回场", pages:[
    {
      title:"红方行动 · 先看最后一击",
      board:row(5,caster,[1,"银角","blue"],ally),
      lines:["本题开始时，银角 **血 1，魔 4**。穿刺能击破银角，蓝方还有魔战士在场。", now],
      choice:quiz("换成普攻击破银角，他还能靠特性1回场吗？",
        ["会",false,"特性1要求「被技能破坏」。普攻不满足条件。"],
        ["不会",true,"穿刺属于技能，普攻则不会触发银角的特性1。"]),
    },
    {
      title:"穿刺击破 · 等待回合末",
      board:row(5,caster,[1,"离场","off"],ally),
      lines:["穿刺花 **1.5 魔**。银角离场，蓝方还有武将，战斗继续。",
        "对银角来说，红方是敌方。下一个敌方武将回合末就检查能否回场，本题正好是**火葬者这回合结束时**。",
        "如果蓝方最后一名武将已被击破，对局已经结束，银角就回不来了。"],
    },
    {
      title:"到达时点 · 蓝方选落点",
      board:row(5,caster,[1,"原格","mark"],[3,"可选","mark"],ally),
      lines:["银角一方可选**任一在场单位周围**的合法格。看这排格子，火葬者和魔战士旁边都能选。",
        "本题由教学代蓝方选，优先回到原格。银角回满血，魔归零，变成 **血 1，魔 0**。"],
      choice:quiz("如果所有合法格都被占了呢？",
        ["等下一次",true,"等下一个敌方武将回合结束，再检查有没有位置。"],
        ["挤开原格上的人",false,"不会挤开其他单位。没有合法格就继续等。"]),
    },
  ]};
}

function counters(battle) {
  const red = battle.units.find(u => u.player_id === 1);
  return {title:"魔和魔力点分两笔看", pages:[
    {
      title:"蓄力 · 先看哪项增加",
      lines:[`红衣当前　**魔 ${red.mana}**　◆ **魔力点 ${red.mana_points}**`,
        "蓝点表示魔，用来付施法费用。◆ 在这里表示红衣积攒的魔力点，决定弓的威力。",
        "蓄力每回合最多 **1 次**。魔 4 → 4，魔力点 4 → 5。"],
      choice:quiz("蓄力后，哪一项决定这一箭的攻值？",
        ["魔 4",false,"魔用来付费。看旁边攒到 5 的魔力点。"],
        ["魔力点 5",true,"弓会记住声明时的 5 点，作为这一击的攻。"]),
    },
    {
      title:"选东 · 认准第一格",
      board:row(6,[0,"红衣","red"],[1,"起点","mark"],[2,"→","mark"],[3,"魔战士","blue"],[4,"→","mark"],[5,"终点","mark"]),
      lines:["选「东」，再点红衣右边紧邻的一格。整条箭路向右延伸 **5 格**。",
        "确认施放时，弓记下攻 5，**魔 4 → 3**，同时 **◆ 魔力点 5 → 0**。这时还没算伤害，点数就已清空。"],
    },
    {
      title:"命中 · 从攻 5 算到扣 1 血",
      lines:["这一箭攻 **5**，魔战士守 **3**。在本题伤害规则下，攻高于守，基础伤害就是 **1 血**。",
        "本题没有其他减伤，魔战士的血从 1 降到 0。即使对手有更多血，这次基础伤害也只有 1。"],
      choice:quiz("同样的箭打中守 5 的目标，只算基础伤害，扣多少血？",
        ["0.5 血",true,"攻 5 等于守 5，扣半血。"],
        ["5 血",false,"5 是用来和守比较的攻值。攻守相等，扣 0.5 血。"]),
    },
  ]};
}

function borrow(battle) {
  const hero = battle.units.find(u => u.hero_code === "excel_r209");
  const donor = battle.units.find(u => u.player_id === 2);
  const {rows} = traitReadout(donor);
  const status = hero.statuses.find(s => s.name === "天眼借特性");
  const picked = status?.trait_label || (status?.trait_number ? "特性" + status.trait_number : "一项特性");
  const line = status
    ? `小十郎借到了**火葬者的${picked}**，剩 **${status.duration} 个本人回合**。火葬者仍有这两项。`
    : "小十郎还没借到。先选火葬者，再从这两项中选一项。";
  return {title:"天眼借到了什么", pages:[
    {
      title:"本局 · 对照两边的特性",
      lines:["**源特性**就是对方本来就有的特性。天眼从公开的源特性中选一项，施放不花魔。",
        ...rows.map(row => `**${donor.name}的${row.label}**　${row.source || row.description}`),line,
        "借特性2时，满足响应条件就能选格挡或反击，连锁速度都是 2。"],
    },
    {
      title:"试试看 · 假设借了火葬者的特性1",
      lines:["看**持有者当前的攻**。特性1原文写攻 1，实际判定为攻不高于 1。",
        "生效时能挡普通敌对技能。普攻、场地效果和忽略魔免的技能不在这项防护内。"],
      choice:quiz(`小十郎当前攻 ${hero.stats.attack}，借到它就能挡普通敌对技能吗？`,
        ["可以",hero.stats.attack <= 1,hero.stats.attack <= 1 ? "当前攻已经满足条件。" : "还差一步。小十郎自己的攻需要降到 1 或更低。"],
        ["还不能",hero.stats.attack > 1,hero.stats.attack > 1 ? "借到特性只表示拥有它，攻还太高。" : "再看当前攻，它已经满足条件。"]),
    },
    {
      title:"再等小十郎行动一次",
      lines:["选定时立刻获得，剩 **2**。小十郎当前回合结束，剩 **1**。",
        "火葬者行动时仍剩 **1**。小十郎下次行动期间仍能用，结束时 **1 → 0**，借来的特性消失。",
        "数「本人回合」只看小十郎。天眼每两个本人回合可用一次。"],
    },
  ]};
}

function control(battle) {
  const warrior = battle.units.find(u => u.hero_code === "excel_r158");
  const status = warrior.statuses.find(s => s.name === "操纵");
  return {title:"谁指挥，何时行动", pages:[
    {
      title:"本局 · 看颜色，再看顺序",
      lines:[status ? `魔战士已改为**红方**，由你指挥。他每次结束回合，操纵就少 1 次。当前还剩 **${status.duration} 次**。` : "魔战士起初是**蓝方**。点操纵，再选魔战士，花 **1 魔**。",
        "行动顺序仍是魂之操纵者 → 魔战士 → 雪巨人。魔战士暂时加入红方，并免受当前己方来源的伤害。"],
      choice:quiz("操纵成功后，怎样让魔战士行动？",
        ["立刻点他移动",false,"他还没轮到。行动顺序没有提前。"],
        ["结束操纵者回合",true,"魔战士排在下一位，轮到他时就能指挥。"]),
    },
    {
      title:"操纵范围 · 试一条边界",
      board:row(6,[0,"中心","red"],[1,"1","mark"],[2,"2","mark"],[3,"3","mark"],[4,"战士","red"],[5,"敌人","blue"]),
      lines:["以操纵者为中心，横竖各向两侧数 **4 格**，构成 **9×9**。上图只截取向右的一段。",
        "魔战士能移动、普攻、用技能。主动移动后身体要全部在框内，技能目标格也要全部在框内。"],
      choice:quiz("假设战士走到第 4 格，能普攻紧邻的第 5 格敌人吗？",
        ["能",false,"距离够近，可敌人在边界外。此时不能选他普攻。"],
        ["不能",true,"普攻目标至少要有一格在操纵范围内。"]),
    },
    {
      title:"回合末 · 什么时候还给蓝方",
      lines:["每到**魔战士自己的回合结束**，剩余次数 **3 → 2 → 1 → 0**。到 0 时恢复原阵营与控制权。",
        "中心会跟随操纵者。他离场后，若战斗还在继续，操纵可以保留，范围沿用最后记录的中心。",
        "被强推到框外不会立即解除操纵。框外不能主动施技，主动位移必须落回框内。"],
    },
  ]};
}

function weather(battle) {
  const effect = battle.field_effects?.find(e => e.weather_name === "大雪崩");
  const ice = battle.units.find(u => u.hero_code === "excel_r071");
  return {title:"大雪崩倒计时", pages:[
    {
      title:"本局 · 同一场天气，两种效果",
      lines:[effect ? `大雪崩还剩 **${effect.duration} 次回合末**。雪巨人速 **${ice.base_stats.speed} + 2 = ${ice.stats.speed}**。`
        : "大雪崩每场一次，不花魔。雪巨人的速将从 **3 提到 5**。",
        "双方冰武将及其召唤物都能加速。火葬者是火属性，本题中不能移动，也不能用主动技能。"],
    },
    {
      title:"推演 · 换火葬者行动",
      lines:["雪巨人走完 5 格，天气仍剩 **5**。只有回合结束才扣次数。",
        "雪巨人结束回合，天气 **5 → 4**。这时两人紧挨着，轮到火葬者。"],
      choice:quiz("此时火葬者还可以做什么？",
        ["普攻雪巨人",true,"天气没封住普攻，雪巨人就在射程内。"],
        ["使用神速",false,"神速是主动技能，被天气限制了。"],
        ["普通移动",false,"火葬者仍在禁移状态。"]),
    },
    {
      title:"推演 · 双方都结束回合",
      lines:["第 1 轮　雪巨人结束 **5 → 4**，火葬者结束 **4 → 3**。",
        "第 2 轮　雪巨人结束 **3 → 2**，火葬者结束 **2 → 1**。",
        "第 3 轮　雪巨人结束 **1 → 0**。天气消失，速回到 3。火葬者恢复移动与主动技能。",
        "本课在移动后完成。这里按双方都不再出招的情况推演。"],
    },
  ]};
}

function equip(battle) {
  const hero = battle.units.find(u => u.hero_code === "excel_r215");
  const sword = battle.units.find(u => u.hero_code === "forged_living_sword");
  const attached = hero.skills.some(s => s.code.startsWith("sword_cancel:"));
  return {title:"阿瓦隆的三种状态", pages:[
    {
      title:"召唤 · 跟谁行动",
      board:row(3,[0,"纹章","red"],[1,"圣剑","mark"],[2,"上衫","red"]),
      lines:["点纹章的「圣剑。阿瓦隆」，选两人之间的空格。每场一次，不花魔。",
        "圣剑是召唤物，刚出现还不能行动。等对手、上衫依次结束回合，**下一轮纹章回合**就能点圣剑。它没有独立回合。"],
      choice:quiz("本题要给上衫装备，谁来用「装备」？",
        ["纹章",false,"纹章负责召唤。点他和上衫中间的剑。"],
        ["圣剑",true,"点剑，选「装备」，再点右边的上衫。"],
        ["上衫",false,"上衫是这次的装备目标。先选剑。"]),
    },
    {
      title:"装备 · 从棋子变成道具",
      lines:[`本局上衫守 **${hero.stats.defense}**。` + (attached ? "圣剑已不占格，上衫多了「取消·圣剑。阿瓦隆」。" : sword ? "圣剑单独占一格。" : "圣剑还未登场。"),
        "圣剑范 1，只能给范围内的**己方剑士武将本体**装备。敌方、其他职业、召唤物和分身都不行。",
        "左边的纹章也是剑士，普通对局中也符合条件。本题指定右边的上衫。装备后守 **2 → 4**。"],
    },
    {
      title:"推演 · 回血与取消",
      board:row(3,[0,"纹章","red"],[1,"落点","mark"],[2,"上衫","red"]),
      lines:["本课在装备后完成。假设上衫只剩 0.5 血，到**上衫本人回合开始**时回复 0.25，变成 **0.75 血**。满血时看不到增加。",
        "在上衫自己的回合点「取消·圣剑。阿瓦隆」，选他周围的合法空格，例如图中落点。",
        "同一把剑重新占格，上衫的守 **4 → 2**。以后不再得到这把剑的回血。"],
    },
  ]};
}

function finalRound(battle) {
  const here = battle.units.filter(u => u.alive && !u.banished && u.position);
  const tally = id => {
    const names = here.filter(u => u.player_id === id).map(u => u.name);
    return `${names.join("、") || "无"}，共 **${names.length} 个**`;
  };
  const skipped = battle.units.filter(u => !here.includes(u)).map(u => u.name);
  const reason = battle.win_reason_code === "round_limit"
    ? `${battle.win_reason_text}**${battle.winner === 1 ? "红方" : "蓝方"}获胜**。`
    : "这只是当前人数。第 30 轮所有行动结束、结算完毕后才比较。";
  return {title:"第 30 轮怎么数", pages:[
    {
      title:"本局 · 逐个点名",
      lines:["红方　"+tally(1),"蓝方　"+tally(2),"本局不计数　"+(skipped.join("、") || "无"),reason,
        "本题红方召出报信乌鸦后，红方结束回合，教学也会让蓝方结束回合。乌鸦没有单独回合，仍计入人数。"],
    },
    {
      title:"普通与 BP · 数单位",
      lines:["只数**存活、有场上位置、未被放逐**的单位。武将、召唤物、分身、坐骑都各算一个，骑手和坐骑分开数。",
        "大体型占多少格都只算一个。被击破后等复活、被放逐、已装备且不占格的剑都不计。",
        "若一方的最后一名武将被击破，对局可能提前结束。不能只靠召唤物等到第 30 轮。"],
      choice:quiz("一名骑手、一匹两格的马和一把已装备的剑，共算几个？",
        ["2 个",true,"骑手和马各算一个，剑没有独立位置。"],
        ["3 个",false,"马只算一个，已装备的剑不占格。合计两个。"]),
    },
    {
      title:"平手 · 只在并列第一中抽取",
      lines:["本局若没召乌鸦，且双方保持 **1 比 1** 到第 30 轮结束，系统会在双方中随机判胜。"],
      choice:quiz("另一局中，三队人数分别为 3、3、2。谁可能获胜？",
        ["只有前两队",true,"并列最多的两队里随机选一队。"],
        ["三队都有机会",false,"只有并列第一的队伍参与随机判胜。"]),
    },
  ]};
}

const examples = {revive,counters,borrow,control,weather,equip,final_round:finalRound};

export function lateExample(id, battle) {
  return Object.hasOwn(examples,id) && battle?.units?.length ? examples[id](battle) : null;
}
