"""Exact source-row assembly for R202 星之罗宾."""

from wujiang.tactical.heroes.f_warrior import FLargeManaDrainSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.star_robin import (
    StarChallengeTrait, StarDefenseGrowthTrait, StarJudgementResetTrait,
    StarJudgementSkill, StarSquareAttackTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r202",
        skill_fragments={
            "吸魔（大）": FLargeManaDrainSkill,
            "¥星的制裁（对一个方向攻击三次，此单位每次收到对方伤害，或保护住伤害，“星之制裁”重置）": StarJudgementSkill,
        },
        traits={
            "攻击3*3": StarSquareAttackTrait,
            "此单位周围13*13的敌方单位不能对此单位以外的单位攻击或主动技能，范围攻击或技能必须同时影响此单位，与此特性冲突的特性或技能无效化": StarChallengeTrait,
            "周围13*13每有对方单位破坏，此单位守+1": StarDefenseGrowthTrait,
        },
        extra_trait_factories=(StarJudgementResetTrait,),
    ))
