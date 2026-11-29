"""R292 confirmed skill assembly; unresolved skills keep the hero hidden."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hysterical_angel_r292 import (
    HystericalDragonBreathSkill, HystericalGodWindSkill,
    HystericalHeavenFireSkill, HystericalHeavenWrathSkill, HystericalSanctuaryTrait,
)
from wujiang.tactical.heroes.temple_archangel import LaserEyeSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r292",
        skill_fragments={
            "龙吸": HystericalDragonBreathSkill,
            "神风【0.5（一回合最多使用一次；3*3；击中有方单位回血）": HystericalGodWindSkill,
            "天怒【0.5（4格；一回合最多使用一次；击中有方单位回血）": HystericalHeavenWrathSkill,
            "天火【0.5（范5；2*2；一回合最多使用一次；击中友方单位回血）": HystericalHeavenFireSkill,
            "镭射眼（一回合一次；范5；挡住此技能的单位受到以下破魔效果：超此单位的反方向尽量移动至边界）": LaserEyeSkill,
        },
        traits={
            "在“天空圣域”中移动次数+1，每次位移后重置技能使用次数": HystericalSanctuaryTrait,
        },
    ))
