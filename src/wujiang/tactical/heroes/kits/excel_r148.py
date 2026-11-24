"""Exact source-row kit for 地狱的金角."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hell_horns import HellGoldAuraTrait, HellGoldHoleSkill, HellGoldRebirthTrait
from wujiang.tactical.heroes.mechanics.hell_core import HellOrbSkill, HellPressureSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r148",
        skills={
            "魔动球": HellOrbSkill,
            "魔压": HellPressureSkill,
            "地狱黑洞": HellGoldHoleSkill,
        },
        traits={
            "每个己方回合开始时对周围造成3的伤害": HellGoldAuraTrait,
            "此单位被技能破坏后，下个对方回合结束时以魔0的状态召唤到任意单位的周围": HellGoldRebirthTrait,
        },
        extra_skill_factories=(lambda: HellOrbSkill(free=True),
                               lambda: HellPressureSkill(free=True)),
    ))
