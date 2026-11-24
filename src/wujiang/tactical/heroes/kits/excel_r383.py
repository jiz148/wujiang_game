"""Exact source-row assembly for R383 耶提。冠军。提玛."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.yeti_champions import PickUpStoneSkill, SmallFrostSkill, YetiFrostTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r383",
        skill_fragments={
            "捡起石头（一回合2次；有1/2概率使用成功；使用成功后可以从以下效果中选择一个：1.攻击次数+1，下次攻击为范3并且无法被回避，2.攻击次数+1，血，魔变满）": PickUpStoneSkill,
            "￥小寒霜（天气变为“寒霜”；2轮）": SmallFrostSkill,
        },
        traits={
            "在“寒霜”中不受到伤害以外的技能影响，并且每次受到伤害，有1/2概率无效化那次伤害": YetiFrostTrait,
        },
    ))
