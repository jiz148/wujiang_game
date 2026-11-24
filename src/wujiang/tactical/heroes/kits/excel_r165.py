"""Exact R165 镜魔法师。银座 source assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mirror_mage import MirrorMovementSkill, MirrorReactionSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r165",
        skills={"镜面反应": MirrorReactionSkill, "镜面移动": MirrorMovementSkill},
    ))
