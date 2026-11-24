"""Exact source-row assembly for R310 反目的从者。加西亚."""

from wujiang.tactical.heroes.garcia_servant import (
    GarciaAutoBetrayal, GarciaBetrayalSkill, GarciaMarkedDeath,
    GarciaNoManaDrain, GarciaNoTurnSkillLimit, GarciaServantSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r310",
        skills={"侍从": GarciaServantSkill, "反目": GarciaBetrayalSkill},
        traits={
            "从“侍从”处于“使用过”的状态时的第6个回合后，每个己方回合结束后都会自动使用“反目”，直到使用成功": GarciaAutoBetrayal,
            "当场上有带有此单位放置的“侍从计数点”的武将被破坏时，此单位能力值重置，大招重置，并且控制权转换到控制破坏那个武将一方": GarciaMarkedDeath,
            "除了“反目”以外，此单位没有回合技能数限制": GarciaNoTurnSkillLimit,
            "无法被吸魔": GarciaNoManaDrain,
        },
    ))
