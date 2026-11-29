"""Exact source-row assembly for R385 耶提。冠军。德祖提."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.yeti_champions import SmallFrostSkill, YetiFrostTrait
from wujiang.tactical.heroes.yeti_dezuti import (
    DezutiBasicWound, DezutiDamageMana, DezutiPierceCoin, DezutiRingAttack,
    DezutiUndyingTrait, YetiUndyingSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r385",
        skill_fragments={
            "加护。不灭之身（一回合一次；在被破坏后才能使用；有1/2概率使用成功；使用成功后在任意己方单位周围7*7内满状态复活，大招不重置，复活的回合可以行动）": YetiUndyingSkill,
            "￥小寒霜（天气变为“寒霜”；2轮）": SmallFrostSkill,
        },
        traits={
            "攻击一周": DezutiRingAttack,
            "每次攻击有1/2几率破魔": DezutiPierceCoin,
            "此单位普攻造成的伤害无法回复": DezutiBasicWound,
            "每次受到伤害后，此单位魔+1": DezutiDamageMana,
            "在“寒霜”中不受到伤害以外的技能影响，并且每次受到伤害，有1/2概率无效化那次伤害": YetiFrostTrait,
        },
        extra_trait_factories=(DezutiUndyingTrait,),
    ))
