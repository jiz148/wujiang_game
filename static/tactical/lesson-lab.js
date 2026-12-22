// Read-only examples. Boards illustrate the given route, including turns beyond
// a lesson's stopping point. Only the lines marked 当前 read the player's board.
function grid(...rows) {
  const cells = [];
  rows.forEach((row, y) => row.forEach((cell, x) => {
    if (cell) cells.push({ x, y, ...cell });
  }));
  return { width: rows[0].length, height: rows.length, cells };
}

const red = label => ({ label, team: "red" });
const blue = label => ({ label, team: "blue" });
const mark = label => ({ label, team: "mark" });
const off = label => ({ label, team: "off" });
const yes = (text, feedback) => ({ text, feedback, correct: true });
const no = (text, feedback) => ({ text, feedback, correct: false });
const quiz = (question, ...options) => ({ question, options });

function stealth() {
  return { title: "隐身时，双方各看见什么？", pages: [
    {
      title: "同一行棋盘，换一边看",
      board: grid(
        [off("己方"), red("红衣"), null, null, blue("魔战")],
        [off("敌方"), null, null, null, blue("魔战")],
      ),
      lines: [
        "红衣花 **1.5 魔** 隐身。上排是你看到的棋盘，下排是没有反隐的对手看到的棋盘。",
        "对手无法直接点选红衣。小心，打到这片区域的范围技能仍可能命中。",
      ],
      choice: quiz("哪一步会让对手重新看见红衣？",
        no("普通移动", "普通移动能保持隐身。试试另一项。"),
        yes("使用蓄力", "蓄力虽不造成伤害，却是技能。使用技能或普攻都会解除这次隐身。")),
    },
    {
      title: "蓄力后，两边都能看见",
      board: grid(
        [off("己方"), red("红衣"), null, null, blue("魔战")],
        [off("敌方"), red("红衣"), null, null, blue("魔战")],
      ),
      lines: [
        "**使用技能 → 隐身解除**。蓄力不花魔，魔力点 4 → 5，红衣现形。",
        "另有一个全场条件。若场上所有武将都隐身，就会一起现形。",
      ],
    },
    {
      title: "换到式这一边，试试点选红衣",
      board: grid([red("式"), blue("红衣")]),
      lines: [
        "这里切换到另一段练习。式的**特性1**写着「反隐」。红衣仍在隐身，你却能看见她并选作普攻目标。",
        "分清两种情况。蓄力让隐身本身结束，反隐让这一方能看见隐身中的目标。",
      ],
    },
  ] };
}

function immunity() {
  return { title: "先看免疫，再看钻地时机", pages: [
    {
      title: "同一口远程龙息，两种结果",
      lines: [
        "**魔免**　猎手挡住龙息，血 1 → 1。换成普通攻击就能打伤猎手。",
        "**物免**　天使能挡敌方普攻，挡不住这次龙息，血 1 → 0.5。",
        "**无敌**　钻地同时提供物免和魔免。技能写着「破魔」只能说明它能穿盾。要绕过魔免，还得有「无视魔免」的效果。",
      ],
    },
    {
      title: "第 1 个自己的回合，花 1 魔钻地",
      board: grid([mark("终"), null], [red("鼠"), blue("魔战")]),
      lines: [
        "从施放这回合算起。潜伏中不能普通移动，也不能用位移技能。**回合结束** 才会让你选钻行落点。",
        "每次正好走 5 步，允许走回头路。无合法路径就留在原地。",
      ],
      choice: quiz("图中上方相邻的空格能当终点吗？",
        yes("能，走满 5 步", "例如上、下、上、下、上。你选合法终点，系统负责走完 5 步。"),
        no("不能，只隔 1 格", "路过同一格也算一步。走 5 步和相距 5 格是两回事。")),
    },
    {
      title: "推演两次受击，看看什么时候安全",
      board: grid([red("鼠"), null], [mark("回"), blue("魔战")]),
      lines: [
        "第 1 回合末钻到上格 → 魔战士普攻 → **物免生效，血 1 → 1**。",
        "第 2 个自己的回合末再钻 5 步，示例选「回」格。魔战士再普攻一次，仍是血 1 → 1。",
      ],
    },
    {
      title: "第 3 个自己的回合开始",
      board: grid([mark("落"), null], [red("鼠"), blue("魔战")]),
      lines: [
        "选 3 格内的合法目标发动 **破魔突袭**，潜伏结束，物免和魔免一起消失。没有目标也会结束。",
        "这条路线选魔战士，攻击无视护盾，血 1 → 0.5。目标仍在场，身边有合法空格，就能再选落点。",
      ],
    },
  ] };
}

function grow() {
  return { title: "两种资源，一整块身体", pages: [
    {
      title: "先看岩石兵何时拿到点数",
      lines: [
        "魔战士声明普攻，**锁定岩石兵 → 魔力点 0 → 2**。此时还没结算伤害。",
        "选「震开」响应，魔 4 → 3。先得到一层护盾，再推开对手，魔力点仍有 2。",
        "轮到岩石兵，用「巨大化」花掉 2 魔力点，魔仍有 3。身体变成 2×2，攻、守、速各加 1。",
      ],
    },
    {
      title: "找出左上角，跟着它数步数",
      board: grid(
        [red("起"), red("原"), mark("终"), mark("新")],
        [red("原"), red("原"), mark("新"), mark("新")],
      ),
      lines: [
        "本例向右下巨大化。移动时用 **左上格** 定位整块身体。红色是起初占的四格，青色是预览终点占的四格。",
        "点原身体右上格右边的「终」，等于把「起」搬到「终」。",
      ],
      choice: quiz("这次向右移动几步？",
        no("1 步", "右边缘离终点 1 格，但起点在左上角。"),
        yes("2 步", "起 → 原 → 终。预览 2/3 步，确认前还可多规划 1 步。确认会用掉 1 次普通移动。")),
    },
    {
      title: "只看左上格，会漏掉障碍",
      board: grid(
        [red("起"), red("原"), mark("终"), mark("新")],
        [red("原"), red("原"), mark("新"), blue("敌")],
      ),
      lines: [
        "试着再走一次，右下角多了一名敌人。左上格虽然空着，**右下格被占**，整块身体就不能停在这里。",
        "规划路线时，每一步都要检查整块身体能否通过。",
      ],
    },
  ] };
}

function giant() {
  return { title: "覆盖几格，实际扣多少血？", pages: [
    {
      title: "一个山岗护卫，占了九格",
      board: grid(
        [mark("中"), mark("中"), blue("守")],
        [mark("中"), mark("中"), blue("守")],
        [blue("守"), blue("守"), blue("守")],
      ),
      lines: [
        "九格属于同一个目标。远程龙息覆盖其中 4 格，山岗护卫的特性4写着「最高受到2格伤害」，所以**只计 2 格**。",
        "这项上限来自山岗护卫的特性。换一个大体型，记得先查它自己的特性。",
      ],
    },
    {
      title: "先算攻击，再换成血量",
      lines: [
        "**覆盖 4 格 → 只计 2 格**。第一格用洁拉的攻 3，第二格加 1 攻，合计攻 4。只结算一次。",
        "**攻 4 对守 6**。攻守相等扣 0.5 血，守每高 1 就减半。这次连减两次，0.5 → 0.25 → 0.125。",
        "山岗护卫剩 **1 − 0.125 = 0.875 血**。第二格加在攻上，不能直接从血条里扣 1。",
      ],
    },
    {
      title: "只去掉格数上限，再算一次",
      lines: ["假设目标仍是守 6，龙息仍覆盖 4 格，这回 4 格全算。"],
      choice: quiz("这次会扣多少血？",
        yes("0.5 血", "多出的 3 格各加 1 攻。3 + 3 = 6，攻 6 对守 6，正好扣 0.5 血。"),
        no("0.125 血", "这是只计 2 格的结果。把另外两格也加到攻击上，再比一次攻守。")),
    },
  ] };
}

function place(unit) {
  return (unit.position.x + 1) + "列" + (unit.position.y + 1) + "行";
}

function mount(units) {
  const horse = units.find(u => u.hero_code === "corpse_zombie_horse");
  const rider = units.find(u => u.hero_code === "excel_r102");
  const current = [];
  if (horse?.position && rider?.position) {
    current.push(rider.mounted_on_unit_id === horse.id ? "**当前已骑乘**" : "**当前已下马**");
    for (const u of [horse, rider]) {
      const moves = u.normal_move_actions_per_turn - u.normal_move_actions_used;
      current.push(u.name + "　" + place(u) + "　普通移动余 " + moves + " 次");
    }
  }
  return { title: "马和骑手各走几次？", pages: [
    {
      title: "先认占格，再看移动机会",
      board: grid([mark("骑马"), off("→"), mark("骑马")], [red("马"), null, red("马")]),
      lines: [
        "图左是起点，右是马带着骑士走 1 步后的样子。僵尸马占上下两格，骑士一直骑在 **上格**。",
        "选择马移动，马的普通移动 1 → 0 次，骑士仍有 1 次。骑乘时对手通常选中的是马。",
      ],
    },
    {
      title: "走到马占格外就下马",
      board: grid([red("马"), mark("骑士")], [red("马"), null]),
      lines: [
        "示例中改选恶灵骑士，向右走出马身，马留在原位。骑士也用掉 1 次普通移动。此时两者只相邻。",
        ...current,
      ],
    },
    {
      title: "下次轮到骑士，怎么上马？",
      board: grid([red("马"), red("骑士")], [mark("甲"), off("乙")]),
      lines: [
        "甲是马的下格，乙是马旁的空格。僵尸马只让己方单格单位骑，已有骑手就不能再上。其他坐骑要看各自的条件。",
      ],
      choice: quiz("让骑士走到哪里，再次骑上这匹空马？",
        yes("甲，马的下格", "骑士停在马身上，自动上马，这次骑在下格。空马也可移动到符合条件的己方单位脚下。"),
        no("乙，马的旁边", "仅仅相邻不会上马。要把马占的格子选作终点。")),
    },
  ] };
}

function possession() {
  return { title: "捆绑的一轮怎么数？", pages: [
    {
      title: "双头蛇回合，捆绑生效",
      board: grid([off("原"), null, mark("蛇战"), null]),
      lines: [
        "双头蛇花 1 魔，从「原」格附到魔战士身上。「蛇战」格里有两个单位。点同格名单里的名字，能分别查看状态。",
        "双头蛇不能独自移动，仍能普攻和用技能。比如让蛇普攻同格的魔战士，若对手不响应，宿主的血 **1 → 0.75**。",
      ],
      choice: quiz("其他单位直接点选攻击目标时，谁能被选中？",
        no("双头蛇", "能查看双头蛇的状态，不代表能直接选它为攻击目标。"),
        yes("魔战士", "魔战士仍可被选中，捆绑期间双头蛇不能被直接选中。")),
    },
    {
      title: "魔战士回合，试着向右走一格",
      board: grid([null, null, off("原"), mark("蛇战")]),
      lines: [
        "施放捆绑的回合刚结束，蛇还在。**宿主照常行动**，向右走 1 步，双头蛇也跟着移动 1 格。",
        "「捆绑」的 **破魔** 能穿盾。假如魔战士有一层盾，蛇能附身并消耗这层盾。如果魔战士还有魔免，捆绑会被挡住，盾也保留。",
      ],
    },
    {
      title: "双头蛇下次回合结束，自动分开",
      board: grid([null, null, red("蛇"), null], [null, null, null, blue("魔战")]),
      lines: [
        "轮到双头蛇时仍在附身，等 **这次双头蛇回合结束** 才解除。魔战士原地不动，蛇自动落到最近的合法格。",
        "按图中路线，蛇落在魔战士左上方。换个局面要看哪里能落脚，左上格被占时不会叠上去。",
      ],
    },
  ] };
}

function copy(units) {
  const dragon = units.find(u => u.hero_code === "excel_r083");
  const twin = units.find(u => u.hero_code === "dragon_rider_copy");
  const clones = units.filter(u => u.hero_code === "standard_clone");
  const current = dragon && twin
    ? ["**当前**　本体 " + dragon.mana + " 魔　复制体 " + twin.mana + " 魔　普通分身 " + clones.length + " 个"]
    : [];
  return { title: "分裂和分身，哪一个能出招？", pages: [
    {
      title: "先分裂，再分身",
      board: grid([red("本体"), mark("复制"), off("分身"), off("分身"), off("分身")]),
      lines: [
        "**分裂**　0 魔，本场一次。多出 1 个完整复制体，血量跟随本体变化，魔分开算。下次轮到本体时，复制体能独立出招。",
        "**分身**　1.5 魔，多出 3 个普通分身，本体停手。分身登场回合不能行动，下一回合可以移动，不能普攻或用技能。",
        ...current,
      ],
    },
    {
      title: "普通分身出现时，看一次换位示意",
      board: grid(
        [off("换前"), red("本体"), mark("复制"), off("分身")],
        [off("换后"), off("分身"), mark("复制"), red("本体")],
      ),
      lines: [
        "普通分身生成时，有合适的同名分身就有 **一半机会** 随机挑一个与本体换位。这里画出发生换位的一种情况，完整复制体不参与。",
        "己方看得到「分身」标记。普通对手看到的是同名龙骑，看不到这个标记。",
      ],
    },
    {
      title: "推演下一回合，先让本体用神速",
      lines: ["接着这套出招，本体 5 − 1.5 = **3.5 魔**，完整复制体仍有 **5 魔**。神速每次花 1 魔。"],
      choice: quiz("本体先用神速，谁的魔会变？",
        no("两边各扣 1", "复制体的血量跟随本体变化，但出招只扣施法者的魔。"),
        yes("只扣本体的魔", "本体 3.5 → 2.5 魔，完整复制体仍有 5 魔。")),
    },
    {
      title: "换复制体也用一次神速",
      lines: ["上一步过后，本体 **2.5 魔**，复制体 **5 魔**。"],
      choice: quiz("这次选完整复制体施放，结算后呢？",
        yes("本体 2.5，复制体 4", "这次只扣复制体的 1 魔。想再出招就看各自的魔和次数。"),
        no("本体 1.5，复制体 5", "这是本体再花 1 魔的结果。这次施法的是复制体。")),
    },
  ] };
}

function summon(units) {
  const owner = units.find(u => u.hero_code === "excel_r324");
  const skill = owner?.skills?.find(s => s.code === "super_messenger_crow");
  const birds = units.filter(u => u.hero_code === "super_messenger_crow" && u.position);
  const current = [];
  if (Number.isFinite(skill?.uses_this_turn)) {
    const free = Math.max(0, 3 - skill.uses_this_turn);
    current.push("**当前**　免费余 " + free + " 次　下次 " + (free ? "免费" : "花 0.5 魔") + "　现有 " + owner.mana + " 魔");
  }
  return { title: "超级信鸦的免费次数", pages: [
    {
      title: "每次手动召唤，只看施法者的次数",
      lines: [
        "武将是 **邪恶英雄。超级信鸦**，召出的单位叫 **报信乌鸦**。点技能再选旁边的空格，每次召出 1 只。",
        "这个武将自己的回合里，手动召唤前三次免费，余量 3 → 2 → 1 → 0。从第四次起每次 0.5 魔，本例第四次魔 5 → 4.5。",
        ...current,
      ],
      choice: quiz("下次轮到超级信鸦，场上仍有 4 只，还能免费召几次？",
        yes("3 次", "本人回合开始时，免费次数恢复到 3。场上已有几只不占用新回合的次数。"),
        no("0 次", "场上数量和本回合手动用了几次分开算。下次轮到超级信鸦会恢复。")),
    },
    {
      title: "按位置认出其中一只",
      board: grid([null, mark("甲"), red("乙"), red("丙")], [null, red("丁"), red("本体"), null]),
      lines: [
        "图里甲乙丙丁都是报信乌鸦。**攻 1　守 3　速 5　范 1　魔 0**。飞行能越过单位，终点仍要能落脚。",
        "相邻敌人的速度减 1，并且不能用实际花 0 魔的技能。多只乌鸦的效果不叠加。",
        ...(birds.length ? ["**当前落点**　" + birds.map(place).join("、")] : []),
      ],
    },
    {
      title: "推演下一回合，选甲向左飞",
      board: grid([mark("甲"), off("原"), red("乙"), red("丙")], [null, red("丁"), red("本体"), null]),
      lines: [
        "甲登场的回合还不能走。**下次轮到召唤者**，你就能选甲，点左边的空格，再确认移动。甲随召唤者行动，不另排回合。",
        "报信乌鸦没有固定倒计时。被击破、作为技能代价牺牲，或召唤者最终阵亡时都可能离场。",
      ],
    },
  ] };
}

const examples = new Map(Object.entries({ stealth, immunity, grow, giant, mount, possession, copy, summon }));

export function labExample(id, battle) {
  const build = examples.get(id);
  return build ? build(battle?.units ?? []) : null;
}
