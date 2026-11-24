"""R147 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.great_god import (
    GodDescendSkill, GodFatalTransformationTrait, GodFormSkill, PiercingStrikeSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r147",
        skills={"穿击": PiercingStrikeSkill, "神化": GodFormSkill,
                "降临": GodDescendSkill},
        traits={"当要受到致命伤害时自动放出神化": GodFatalTransformationTrait},
    ))
