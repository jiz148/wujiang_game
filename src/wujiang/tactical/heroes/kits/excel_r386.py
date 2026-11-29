"""Exact source-row assembly for R386 耶提。尼亚姆."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.yeti_champions import SmallFrostSkill, YetiFrostTrait
from wujiang.tactical.heroes.yeti_niyam import (
    NiyamAIPolicy, NiyamAttackConsumesMarkers, NiyamAttackGate,
    NiyamAttackPenetration, NiyamDamageDestroys, NiyamGlobalTargeting,
    NiyamLightWallSkill, NiyamMeditateSkill, NiyamNatureSkill,
    NiyamTeleportSkill, NiyamTranscendSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r386",
        skill_fragments={
            "￥瞬移": NiyamTeleportSkill,
            "光墙": NiyamLightWallSkill,
            "静坐（一回合一次；1/2概率给此单位上放置一个“尼亚姆指示物”，最多放置3个）": NiyamMeditateSkill,
            "自然（一回合一次；1/2概率所有己方单位血，魔全满）": NiyamNatureSkill,
            "超越（一回合一次；1/2概率所有己方单位攻+2，守+2，一轮）": NiyamTranscendSkill,
            "￥小寒霜（天气变为“寒霜”；2轮）": SmallFrostSkill,
        },
        traits={
            "受到此单位伤害的单位直接被破坏": NiyamDamageDestroys,
            "此单位可以攻击或者技能场上任意一个格子": NiyamGlobalTargeting,
            "此单位上如果没有3个“尼亚姆指示物”则不能攻击": NiyamAttackGate,
            "攻击后拿掉此单位上的三个“尼亚姆指示物”": NiyamAttackConsumesMarkers,
            "此单位的攻击无视物免，破魔，无法被回避": NiyamAttackPenetration,
            "在“寒霜”中不受到伤害以外的技能影响，并且每次受到伤害，有1/2概率无效化那次伤害": YetiFrostTrait,
        },
        ai_policy=NiyamAIPolicy(),
    ))
