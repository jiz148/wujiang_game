"""Exact source-fragment assembly for R209 龙的右眼。小十郎."""

from wujiang.tactical.heroes.dragon_right_eye import (
    FanTianGateSkill, HeavenEyeSkill, KotaroAIPolicy, KotaroParrySkill, KotaroParryTrait,
    OneHeartBladeSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r209",
        skills={"樊天门": FanTianGateSkill, "天眼": HeavenEyeSkill,
                "一心一刀": OneHeartBladeSkill},
        traits={"每个对方回合有两次机会挡开攻击或技能，破魔技能对此特性无效":
                KotaroParryTrait},
        extra_skill_factories=(KotaroParrySkill,),
        ai_policy=KotaroAIPolicy(),
    ))
