"""Source-row wiring for R269; publication awaits two-Blade overlap answer."""

from wujiang.tactical.heroes.blade_swordsman import (
    BladeAIPolicy, BladeLoneHeroTrait, BladeNullAuraTrait,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r269",
        traits={
            "此单位周围的单位无效化": BladeNullAuraTrait,
            "当场上没有其他己方武将时此单位攻守速+1，普攻破魔，自然回魔": BladeLoneHeroTrait,
        },
        ai_policy=BladeAIPolicy(),
    ))
