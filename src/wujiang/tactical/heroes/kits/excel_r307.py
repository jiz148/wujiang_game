"""Exact source assembly for R307 机关傀儡12号."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.puppet_twelve import (
    PuppetCounterTrait, PuppetCreateSkill, PuppetCurseSkill, PuppetSurpriseSkill,
    PuppetSwaySkill, PuppetWallSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r307",
        skills={
            "傀儡制造": PuppetCreateSkill,
            "粗人意料！": PuppetSurpriseSkill,
            "傀儡之墙": PuppetWallSkill,
            "傀儡的诅咒": PuppetCurseSkill,
            "傀儡的摇曳": PuppetSwaySkill,
        },
        traits={"每次有一个己方同名单位被破坏": PuppetCounterTrait},
    ))
