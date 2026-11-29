"""Exact source-fragment assembly for R190 白角龙."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.hell_dragon import HellDragonBreathSkill
from wujiang.tactical.heroes.white_horn_dragon import (
    BlackGaleSkill, FatalHornDrillSkill, SilverGaleSkill, WhiteHornSustainTrait,
    WhiteMiracleSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r190",
        skill_fragments={
            "龙吸": HellDragonBreathSkill,
            "白色的奇迹（一回合一次，4*4，被击中的对方单位血＊1/2，破魔，此技能每击中一个单位后此单位攻＋1）": WhiteMiracleSkill,
            "必杀角钻（一回合一次；3格，破魔；使用后攻－3，最低到1）": FatalHornDrillSkill,
            "¥银色狂风（对周围以及身前4*4造成伤害，威力4）": SilverGaleSkill,
            "￥黑色狂风（对周围以及身前4*4造成伤害，并且使用后此单位的攻不会变化）": BlackGaleSkill,
        },
        traits={
            "每次造成伤害，此单位血+1/4，并且直到下个回合结束前守+1": WhiteHornSustainTrait,
        },
        attributes={"footprint_width": 2, "footprint_height": 2,
                    "entry_footprint_width": 2, "entry_footprint_height": 2},
    ))
