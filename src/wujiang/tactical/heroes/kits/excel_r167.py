"""Exact R167 箭王 source assembly."""

from wujiang.tactical.heroes.arrow_king import (
    ArrowRainSkill, BindingShotSkill, RopeAnchorSkill, RopeReturnSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r167",
        skills={"箭雨": ArrowRainSkill, "绳索": RopeAnchorSkill, "束缚击": BindingShotSkill},
        extra_skill_factories=(RopeReturnSkill,),
    ))
