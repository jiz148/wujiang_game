"""Public, read-only explanation of the point pool separate from current mana."""
from __future__ import annotations

import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .core import Battle, Unit


# Only personal gains belong here. Chant and the goblin raider, for example,
# grant points to another unit. Never guess a past caster from the log.
_GAIN_SKILLS = {
    "black_arm_toggle", "black_ritual", "brutal_policy", "clockwork", "divine_qi", "enter_darkness",
    "goblin_emperor_raid", "hero_king_sword_chant", "hope_victory_sword",
    "iaido_charge", "kamui_claw", "kamui_letter", "kings_way",
    "messenger_creation", "nuclear_rush", "red_charge", "yubert_swap",
}
_GAIN_TRAITS = {
    "用魔积点", "未伤蓄势", "胡帕轮初献祭", "苑魔食技", "恶魔之血", "受伤积点",
    "破敌之风", "哥布林的秘药", "四月一日魔力点", "噬血魔力点", "D。魔力点",
    "攻击魔力点+1", "伤害技能魔力点", "受攻击蓄能", "敌格伤害尝试蓄点",
    "星辰感应", "暴君龙魔力点", "吸血鬼魔力点",
}

# A few skills implement prepayment directly, without mana_point_cost.
_CUSTOM_COSTS = {
    "deceptive_space": 1, "focus_reset": 3, "kamui_hawk": 1,
    "messenger_reincarnation": 2, "mimic_skill": 1,
}
_SKILL_NOTES = {
    "black_arm_toggle": "切换黑暗之臂至少需 1 点。开启后每攻击一名敌人获得 1 点，每回合末消耗 1 点。",
    "deadly_bow": "致命之弓以当前点数为攻值，声明时清空点数。",
    "origin_burst": "起源爆发消耗全部点数，依次补魔、回血，再以余点决定伤害范围。",
}
_TRAIT_NOTES = {
    "受攻击蓄能": "每次成为普攻目标时获得 2 点。",
    "回血耗点": "每次实际回血消耗 1 点。",
    "噬血魔力点": "噬血最多积至 8 点。",
    "八点魔力点防护": "持有至少 8 点时免疫技能伤害。",
    "血咒永久化": "达到 3 点后，新施加的血咒永久生效且可叠加。",
    "聚变爆炸": "被破坏后，以当前点数为攻值结算爆炸。",
    "暴君龙魔力点": "自身回合开始时，每点回复 1/4 血。",
}


def mana_point_display(unit: Unit, battle: Battle) -> dict | None:
    """Describe the visible unit's own resource without probing or using skills.

    Point users keep an explicit zero. An ordinary unit only gets this row
    after it receives points, including from a spell such as Chant.
    """
    value = unit.mana_points
    limit = getattr(unit, "max_mana_points", None)
    if limit is not None and not math.isfinite(limit):
        limit = None
    sources = []
    costs = []
    notes = []
    for skill in unit.skills:
        if getattr(skill, "hidden", False):
            continue
        code = skill.code
        if code in _GAIN_SKILLS:
            sources.append(skill.name)
        cost = getattr(skill, "mana_point_cost", None)
        if cost is None:
            cost = getattr(skill, "point_cost", None) or _CUSTOM_COSTS.get(code)
        if cost:
            costs.append(f"「{skill.name}」消耗 {cost:g} 点")
        if code in _SKILL_NOTES:
            notes.append(_SKILL_NOTES[code])
    for trait in unit.traits:
        if getattr(trait, "hidden", False):
            continue
        if trait.name in _GAIN_TRAITS:
            sources.append(trait.display_label())
        if trait.name in _TRAIT_NOTES:
            notes.append(_TRAIT_NOTES[trait.name])
    if not (value or limit or sources or costs or notes):
        return None
    if any(status.name == "MK2" and not getattr(status, "hidden", False) for status in unit.statuses):
        notes.append("穿过单位时按剩余点数结算攻击，攻值最高为 6，按实际伤害扣点。")
    if costs:
        notes.insert(0, "，".join(costs) + "。")
    row = {
        "name": "魔力点", "short": "魔点", "value": value,
        "description": "".join(notes) or "与当前魔分开计算，可支付标明消耗魔力点的技能费用。",
    }
    if limit is not None:
        row["limit"] = limit
    if sources:
        row["source"] = "、".join(dict.fromkeys(sources))
    return row
