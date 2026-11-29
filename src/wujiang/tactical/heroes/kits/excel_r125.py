"""R125 exact source-row kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.spirit_medium_hikari import SpiritMediumSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r125",
        skill_fragments={
            "禁术。灵媒术（一回合一次；血*1/2发动；满状态召唤在战斗中破坏的单位；被召唤单位不能离开此单位周围9*9的范围，否则破坏；此单位获得任意破坏单位的一项能力值，一个技能或一个特性）": SpiritMediumSkill,
        },
    ))
