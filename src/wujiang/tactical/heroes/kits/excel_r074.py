"""R074 D. Crow exact source-fragment assembly."""

from wujiang.tactical.heroes.crow_d import CrowCutSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r074",
        skill_fragments={
            "切（3轮一次；随时使用；对方场上任意一次攻击或技能或移动无效）": CrowCutSkill,
        },
    ))
