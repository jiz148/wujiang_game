"""Small exercises use ordinary heroes and public actions, with fixed opening positions."""
from __future__ import annotations

from dataclasses import dataclass

ZELA = "excel_r188"
WARRIOR = "excel_r158"
FIRE = "fire_funeral"
SNOW = "excel_r071"
GENERAL = "excel_r215"
RED = "excel_r029"
ROCK = "excel_r045"
HUNTER = "excel_r088"


@dataclass(frozen=True)
class Piece:
    code: str
    x: int
    y: int
    team: int = 1
    hp: float | None = None
    mana: float | None = None


@dataclass(frozen=True)
class Step:
    id: str
    title: str
    instruction: str
    allowed: tuple[str, ...]
    hint: str = ""
    cell: tuple[int, int] | None = None
    # A board starts a new exercise. Order of pieces is their turn order.
    board: tuple[Piece, ...] = ()
    # Formal actions of the scripted opponent on entering this step.
    script: tuple[dict, ...] = ()
    # The opponent normally declines reactions.
    response: dict | None = None
    # Restrict single-unit targets when more than one legal choice exists.
    target: str | None = None


@dataclass(frozen=True)
class Lesson:
    title: str
    summary: str
    steps: tuple[Step, ...]


END = {"type": "end_turn"}


def attack(target: str) -> dict:
    return {"type": "attack", "target": target}


def move(x: int, y: int) -> dict:
    return {"type": "move", "x": x, "y": y}


LESSONS = {
    "first_duel": Lesson("初次交锋", "移动和普攻各有机会。敌人出手时，还可以消耗魔力连锁防守。", (
        Step("select_unit", "找到你的武将", "你控制红方的洁拉。击败蓝方魔战士就能赢。先点一下洁拉。",
             (), "金边是当前行动者。洁拉的整圈血环代表 1 血，下方蓝点表示魔力。", (2, 3), (Piece(ZELA, 2, 3), Piece(WARRIOR, 7, 3, 2))),
        Step("move", "靠近两格", "范就是射程。洁拉范 3，敌人在 5 格外。选移动，向右走两格并确认。",
             ("move",), "点金色目标格可自动规划路径，确认前可以撤销。", (4, 3)),
        Step("basic_attack", "现在够得着了", "选普攻，再点魔战士。注意看他的血环。",
             ("attack",), "洁拉能沿横、竖或斜线普攻。这名敌人在正右方第三格。", (7, 3)),
        Step("end_turn", "为什么扣半血？", "洁拉攻 3，魔战士守 3。攻守相等扣半血。点结束回合，轮到对手。",
             ("end_turn",), "回合条会显示接下来谁行动。"),
        Step("reaction", "攻击还没落下", "试用光墙保护自己，花 1 魔挡下这次攻击。这叫连锁。也可以不响应，承受半血伤害。",
             ("chain_react", "chain_skip"), "选光墙和洁拉，再点确认响应。响应会先于原攻击结算。",
             script=(move(5, 3), attack(ZELA))),
        Step("finish", "打出最后一击", "选远程龙息，拖出覆盖敌人的 2×2 并确认，或直接普攻。",
             ("remote_dragon_breath", "attack"), "从敌人格子向右下拖一格，检查命中预览再确认。", (5, 3), script=(END,)),
    )),
    "actions": Lesson("一回合能做多少事？", "每次打掉 0.25 血。主动技能和普攻次数分开计算。", (
        Step("combo", "本回合击败雪巨人", "敌人还剩 0.75 血，洁拉有 4 魔。用普攻和远程龙息打出三次伤害，顺序自定。",
             ("attack", "remote_dragon_breath"), "攻 3 打守 4，每击 0.25。远程龙息每次 2 魔，能用两次，普攻不耗魔。",
             (5, 3), (Piece(ZELA, 2, 3, mana=4), Piece(SNOW, 5, 3, 2, hp=.75))),
    )),
    "aim": Lesson("攻击与范围", "穿刺和龙息都命中了两名敌人，龙息还避开了队友。", (
        Step("speed", "先扩大移动范围", "敌人太远。先给火葬者使用神速，下次普通移动最多可走 5 格。",
             ("shensu",), board=(Piece(FIRE, 1, 4), Piece(SNOW, 7, 4, 2), Piece("bard", 8, 4, 2))),
        Step("approach", "走到敌人面前", "移动到右边第 5 格。不要占用准备攻击的两格。",
             ("move",), "神速增加这次移动的距离，不会多送一次普通移动。", (6, 4)),
        Step("pierce", "一线双击", "穿刺要贴身。沿同一排向右选两格，同时命中雪巨人和吟游诗人。",
             ("pierce",), "从雪巨人向右拖到吟游诗人，或点雪巨人后用方向箭头向右调整。"),
        Step("area", "换个方向，避开友军", "换洁拉上场。拖动远程龙息覆盖两名蓝方武将，不要覆盖下方队友。",
             ("remote_dragon_breath",), "从最左边的敌人往右上拖一格。", (5, 4),
             (Piece(ZELA, 2, 4), Piece(SNOW, 5, 4, 2), Piece("bard", 6, 4, 2), Piece(WARRIOR, 5, 5))),
    )),
    "defense": Lesson("如何活下来？", "变硬提升守，保护给自己两层盾。回避要走出选区，震开先加盾再尝试推人。", (
        Step("harden", "先提高守", "使用变硬，让魔战士的守从 3 增到 4。可查看状态的来源和剩余轮数。",
             ("harden",), board=(Piece(WARRIOR, 4, 4), Piece(FIRE, 5, 4, 2))),
        Step("yield", "留魔防守", "点结束回合，等对手攻击。留 1 魔使用保护。",
             ("end_turn",)),
        Step("protect", "两层护盾", "用保护接住火葬者的普攻。它只保护自己，护盾持续到本回合结束。",
             ("chain_react",), "选保护，再确认响应。", script=(attack(WARRIOR),)),
        Step("jump", "飞过队友", "保护挡下了普攻。换军神。上衫，使用飞跃，向右越过队友。",
             ("fly_leap",), "飞跃花 1 魔，沿直线恰好走 3 格，能穿人。", (4, 4),
             (Piece(GENERAL, 1, 4), Piece(ZELA, 7, 4, 2), Piece(WARRIOR, 2, 4))),
        Step("jump_end", "对手的回合", "点结束回合。对方将使用龙息，这次试试躲开。", ("end_turn",)),
        Step("dodge", "回避到安全格", "对手发动远程龙息，用回避走出 2×2 受击区。",
             ("chain_react",), "移到左侧一格即可。合法落点不一定安全。",
             script=({"type": "skill", "skill_code": "remote_dragon_breath",
                      "cells": [{"x": x, "y": y} for x in (4, 5) for y in (4, 5)]},)),
        Step("repel", "把对手推开", "龙息落空了。换火葬者，用震开先得一层盾，再推开魔战士。",
             ("chain_react",), "敌人离开后，普攻仍打原声明格。刚获得的护盾会挡住它。",
             board=(Piece(WARRIOR, 5, 4, 2), Piece(FIRE, 4, 4)), script=(attack(FIRE),)),
    )),
    "support": Lesson("并肩作战", "光墙能保护在范内、直线上且正受影响的友军。每个目标 1 魔，仅本次连锁有效。", (
        Step("position", "站到队友的支援线上", "看顺序条，接下来魔战士会攻击队友。把洁拉移动到队友正左一格。",
             ("move",), "受保护的队友要在洁拉的范内，并与她在同一条横线、竖线或斜线上。", (3, 4),
             (Piece(ZELA, 1, 3), Piece(WARRIOR, 5, 4, 2), Piece("excel_r327", 4, 4, hp=.5))),
        Step("wait", "轮到对手了", "看清下一位行动者，保留魔力，点结束回合。",
             ("end_turn",)),
        Step("support", "保护队友", "选择光墙，为半血的盖泽尔挡下普攻。后加入的连锁先结算。",
             ("chain_react",), "点选队友再确认响应。先看预览，遇到贯穿时护盾未必能救下队友。", (4, 4), script=(attack("excel_r327"),)),
        Step("together", "一次保护两人", "盖泽尔获救了。新局面中，光墙要同时选中自己和队友，合计 2 魔。",
             ("chain_react",), "点两名红方单位，检查魔力消耗后确认。",
             board=(Piece(ZELA, 7, 4, 2), Piece(ZELA, 4, 4), Piece("excel_r191", 4, 5)),
             script=({"type": "skill", "skill_code": "remote_dragon_breath",
                      "cells": [{"x": x, "y": y} for x in (4, 5) for y in (4, 5)]},)),
    )),
    "graduate": Lesson("初试身手", "回避让盲人剑士重获普攻。对艾莉则要先普攻，本回合用过主动技能就伤不到她。", (
        Step("first_strike", "盲人剑士的第一击", "先看双方详情里的特性。用普攻选中上衫，确认周围八格，留意普攻次数。",
             ("attack",), "你的速是 0，但特性允许你花魔力移动。",
             board=(Piece("excel_r120", 4, 4), Piece(GENERAL, 5, 4, 2)),
             response={"type": "chain_react", "action_code": "evasion", "x": 6, "y": 4}),
        Step("chase", "上衫躲开了", "读懂盲人剑士的特性，设法在本回合继续追击。对方不会再回避。",
             ("attack", "move"), "完整回避会重置剑士的普攻次数。每格耗 1 魔，可多次移动，靠近后再普攻。"),
        Step("investigate", "击败艾莉", "现在由火葬者对艾莉，读完她的特性再决定本回合怎么赢。",
             ("attack", "move", "shensu", "harden", "pierce"),
             "艾莉的特性会免去用过主动技能的单位对她的后续伤害。试试先靠近，再普攻。",
             board=(Piece(FIRE, 2, 4), Piece("ellie", 6, 4, 2))),
    )),
    "stealth": Lesson("看不见的敌人", "隐身限制直接选人。反隐能看穿隐身，区域技能也可能打中隐身者。", (
        Step("hide", "让对方失去目标", "使用红衣的隐身。留意状态条，你仍能看见自己的棋子。",
             ("stealth",), board=(Piece(RED, 3, 4), Piece(WARRIOR, 6, 4, 2))),
        Step("reveal", "隐身什么时候结束？", "使用蓄力，再查看自己的状态。技能会让红衣显形。",
             ("red_charge",), "对手即使无法直接点到你，仍可能用区域覆盖你的格子。"),
        Step("detect", "看穿隐身", "上一段里，蓄力让红衣现形了。现在换到式这一边，试试直接普攻隐身中的红衣。",
             ("attack",), "红衣仍带着隐身。式的特性1让己方能直接选中她。", (5, 4),
             (Piece(RED, 5, 4, 2), Piece("excel_r079", 4, 4)), script=({"type": "skill", "skill_code": "stealth"}, END)),
    )),
    "immunity": Lesson("不一样的免疫", "物免通常挡普攻，魔免通常挡技能。钻地同时获得两种免疫，但限制自身移动。", (
        Step("test_magic", "两种免疫", "上方猎手魔免，下方天使物免。用远程龙息同时覆盖两人，看看谁会掉血。",
             ("remote_dragon_breath",), "从下方天使向右上拖一格，选区包含两人。", (5, 4),
             (Piece(ZELA, 2, 3), Piece("excel_r113", 5, 4, 2), Piece(HUNTER, 5, 3, 2))),
        Step("test_attack", "换一种攻击", "只有天使掉了半血。现在试试普攻魔免的猎手。",
             ("attack",), "魔免挡住技能，普通攻击仍然有效。", (5, 3), target=HUNTER),
        Step("dive", "钻地获得无敌", "普攻打伤了猎手。换钢钻甲的人形鼠，使用钻地同时获得两种免疫。",
             ("drill_underground",), "同时获得物免与魔免两轮，潜伏时不能普通移动或使用位移技能。",
             board=(Piece("excel_r043", 4, 4), Piece(WARRIOR, 5, 4, 2))),
    )),
    "grow": Lesson("巨人的脚步", "巨大化消耗魔力点，与当前魔分开计算。移动必须让整个身体都能通过。", (
        Step("store", "受到攻击就能蓄能", "魔战士声明普攻，岩石兵就获得了 2 魔力点。用震开挡下攻击。",
             ("chain_react",), "即使没有受到伤害也能蓄能。",
             board=(Piece(WARRIOR, 2, 4, 2), Piece(ROCK, 3, 4)), script=(attack(ROCK),)),
        Step("grow", "把魔力点变成体型", "岩石兵没有受伤，仍有 2 魔力点。用巨大化，选一个空旷方向，点完成选择。",
             ("rock_grow",), "被声明普攻就能积累点数。每次巨大化消耗 2 点，攻守速各加一。",
             script=(END,)),
        Step("large_move", "检查全身路径", "看看魔力点的变化。选择移动，预览整块新占地并确认。",
             ("move",), "以标出的参照格为准选择终点，整块身体一起移动。"),
    )),
    "giant": Lesson("巨大的代价", "范围命中多格通常每多一格伤害值加一。山岗护卫至多计算两格，先看特性再估伤害。", (
        Step("many_cells", "一次命中四格", "用洁拉的远程龙息，覆盖山岗护卫身体内完整的 2×2 区域。",
             ("remote_dragon_breath",), "试着从山岗护卫左上角向右下拖。至少一个选区格要在施法范围内。",
             board=(Piece(ZELA, 2, 4), Piece("excel_r101", 5, 4, 2))),
    )),
    "mount": Lesson("人马一体", "坐骑移动会带上骑手。骑手自己走下就分开。通常先攻击坐骑，直击骑手需要明确权限。", (
        Step("ride", "让坐骑带人走", "点上方的僵尸马，移动一格，观察恶灵骑士跟随。",
             ("move",), "先选同格的坐骑，再选择移动。两者各有自己的移动机会。",
             board=(Piece("excel_r102", 3, 4), Piece(WARRIOR, 8, 4, 2))),
        Step("dismount", "让骑士下马", "这次点上方的恶灵骑士，走到旁边空格。两枚棋子会分开。",
             ("move",), "下次走回符合条件的坐骑占地，就能重新乘骑。"),
    )),
    "possession": Lesson("寄生与附身", "附身后两个单位仍然各有资料。查看同格列表，再按具体技能判断谁能被选中。", (
        Step("bind", "同格也有两个单位", "使用双头蛇的捆绑，选中魔战士。查看同格的附身者与宿主。",
             ("double_snake_bind",), "选择蓝方魔战士。附身持续一轮，解除时回到附近合法格。", (5, 4),
             (Piece("excel_r283", 3, 4), Piece(WARRIOR, 5, 4, 2))),
    )),
    "copy": Lesson("真假难辨", "普通分身和完整复制体的能力不同。完整复制通常共魔，D。龙骑的分裂明确独立用魔。", (
        Step("clone", "创造完整复制体", "用 D。龙骑的分裂，在范内空格生成一个独立用魔的自己。",
             ("dragon_rider_split",), "分裂是每场一次的大招。复制体也不能再用一次分裂。",
             board=(Piece("excel_r083", 3, 4), Piece(WARRIOR, 8, 4, 2))),
        Step("split", "再看普通分身", "检查复制体的魔力。点上方左侧的本体，使用分身，比较行动限制。",
             ("split",), "普通分身有登场限制。不要把所有复制都理解成随机换位。"),
    )),
    "summon": Lesson("召唤师", "乌鸦没有独立回合，多只乌鸦的减速不叠加。前三次免费，之后每次消耗 0.5 魔。", (
        Step("summon_three", "召唤三只乌鸦", "连续使用报信乌鸦三次，每次都选择身边空格。观察免费次数。",
             ("super_messenger_crow",), "换一个紧邻自己的空格。已被单位占用的位置不能放。",
             board=(Piece("excel_r324", 4, 4), Piece(WARRIOR, 8, 4, 2))),
        Step("summon_paid", "第四只要付费", "再召一只。比较前三次和第四次的消耗，看看行动条是否增加新回合。",
             ("super_messenger_crow",)),
    )),
    "revive": Lesson("死而复生", "银角被技能击破后，在敌方武将回合末以 0 魔回场。若他是最后一将，对局会先结束。", (
        Step("destroy", "用技能击破银角", "地狱的银角仍有一名队友。读读他的特性1，再用穿刺击破他。",
             ("pierce",), "选火葬者右边连续两格。", (5, 4),
             (Piece(FIRE, 4, 4), Piece("excel_r108", 5, 4, 2), Piece(WARRIOR, 8, 4, 2))),
        Step("return", "看他什么时候回来", "结束回合，观察银角能否回来。下次若他是最后一将，结果会不同。",
             ("end_turn",)),
    )),
    "counters": Lesson("魔力之外", "蓄力增加魔力点。致命之弓支付 1 魔，按魔力点定威力，并在声明时清空点数。", (
        Step("charge", "点数和魔力分开看", "使用蓄力，让红衣的魔力点加一。注意蓝色的魔力有没有少。",
             ("red_charge",), board=(Piece(RED, 2, 4), Piece(WARRIOR, 5, 4, 2))),
        Step("spend", "用点数定威力", "用致命之弓，先选向东，再点右边第一格。比较魔和魔力点的变化。",
             ("deadly_bow",), "向右确认第一格，攻击延伸五格。这一箭会消耗 1 魔并清空魔力点。", (3, 4)),
    )),
    "borrow": Lesson("借来的力量", "天眼借的是源特性。从当前算起，到小十郎第二次回合结束时失效。对方保留原特性。", (
        Step("eye", "先选特性的主人", "用小十郎的天眼选中火葬者，寻找可借的特性。",
             ("kotaro_heaven_eye",), "只显示当前公开的源特性。", (5, 4),
             (Piece("excel_r209", 3, 4), Piece(FIRE, 5, 4, 2))),
        Step("trait", "选择源特性", "读火葬者的特性1和特性2原文，选择其中一项。小十郎将暂时获得它。",
             ("damage_choice",)),
    )),
    "control": Lesson("夺取控制", "操纵改变控制关系，并保留原本的回合槽。被操纵者只能在指定范围活动。", (
        Step("take", "控制对方的武将", "用魂之操纵者的操纵，选择魔战士。对方仍有另一名武将。",
             ("soul_control",), "每当魔战士结束回合，操纵少 1 次，共 3 次。活动边界以操纵者为中心，大小为 9×9。", (5, 4),
             (Piece("excel_r078", 3, 4), Piece(WARRIOR, 5, 4, 2), Piece(SNOW, 8, 4, 2)), target=WARRIOR),
        Step("yield_control", "查看原来的顺位", "结束操纵者的回合，留意魔战士下一次行动由谁控制。", ("end_turn",)),
        Step("controlled_move", "指挥魔战士", "选择被操纵的魔战士，移动到附近一个空格。", ("move",)),
    )),
    "weather": Lesson("天地变色", "大雪崩限制非冰武将的移动和主动技能，双方冰武将及其召唤物都能受益。", (
        Step("snow", "让天气改变战场", "使用雪巨人的大雪崩。看自己的速和敌人的限制状态。",
             ("big_avalanche",), "天气影响双方。冰属性单位速加二。", board=(Piece(SNOW, 2, 4), Piece(FIRE, 8, 4, 2))),
        Step("snow_move", "试试加速后的距离", "雪巨人的速已提升。向右移动 5 格，走到火葬者旁。",
             ("move",), "现在能走到原来够不着的位置。", (7, 4)),
    )),
    "equip": Lesson("圣剑的主人", "阿瓦隆只能装备给己方剑士。装备后持有者守加二，并在本人回合开始时回复四分之一血。", (
        Step("forge", "召唤圣剑", "在纹章与队友之间召唤「圣剑。阿瓦隆」。", ("forge_avalon",),
             "召唤物登场时不能立即行动。", (4, 4), (Piece("excel_r311", 3, 4), Piece(WARRIOR, 8, 4, 2), Piece(GENERAL, 5, 4))),
        Step("equip_wait", "等到下一次行动", "结束纹章的回合，让召唤物等到下一轮。", ("end_turn",)),
        Step("equip_ally", "确认职业", "军神。上衫是己方剑士。查看他的守，再结束回合，让纹章继续行动。",
             ("end_turn",), script=(END,)),
        Step("sword", "让圣剑选择主人", "点阿瓦隆本体，选择装备，再点军神。上衫，看看守的变化。",
             ("sword_equip",), "若未看见装备按钮，先点剑的棋子。", target=GENERAL),
    )),
    "final_round": Lesson("最后一轮", "第 30 轮结束后，按场上存活单位数判胜，召唤物、分身和坐骑都算，大型单位只算一个。并列第一时随机判胜。", (
        Step("outnumber", "第 30 轮，双方各一人", "不必强攻。用邪恶英雄。超级信鸦召一只报信乌鸦，把在场人数变成 2 比 1。",
             ("super_messenger_crow",), "仍需保证己方武将存活。若最后一将已被击破，不会等到数人数。",
             board=(Piece("excel_r324", 3, 4), Piece(WARRIOR, 8, 4, 2))),
        Step("round_end", "按人数判胜", "结束回合。对手也会结束回合，观察第 30 轮如何判胜。", ("end_turn",)),
    )),
}
