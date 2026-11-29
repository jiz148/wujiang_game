"""Exact source-row assembly for R384 耶提。冠军。米提."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.yeti_champions import (
    MitiAIPolicy, MitiBlockRecoilTrait, NaturalBlessingSkill, SmallFrostSkill, YetiFrostTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r384",
        skill_fragments={
            "自然加护（一回合一次；有1/2概率使用成功；使用成功后可以从以下效果中选择一个：1.攻+1，守+1，1轮，2.血，魔变满）": NaturalBlessingSkill,
            "￥小寒霜（天气变为“寒霜”；2轮）": SmallFrostSkill,
        },
        traits={
            "挡住此单位攻击的单位向此单位相反方向尽量直线位移6格，直到碰到单位或地形，若碰到单位，之前被攻击的单位和被碰到的单位同时受到此单位攻击的伤害（可以连锁这次伤害）": MitiBlockRecoilTrait,
            "在“寒霜”中不受到伤害以外的技能影响，并且每次受到伤害，有1/2概率无效化那次伤害": YetiFrostTrait,
        },
        ai_policy=MitiAIPolicy(),
    ))
