"""R053 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.foundation import BasicAttackPierceTrait
from wujiang.tactical.heroes.shadow_stab import (
    ShadowGroupStealthSkill, ShadowKillHarvestTrait, ShadowStealthBondTrait,
    ShadowTribeSkill, ShadowTrickSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r053",
        skill_fragments={
            "¥暗影部落（复制3个自己；破坏一个武将后所有此技能召唤的单位破坏，此技能重置）": ShadowTribeSkill,
            "隐身": ShadowGroupStealthSkill,
            "暗影特技（一回合一次；尽可在场上没有此单位的同名单位时才能使用；范5；在集中位置复制一个此单位；那个单位当回合可以行动）": ShadowTrickSkill,
        },
        traits={
            "普攻破魔": BasicAttackPierceTrait,
            "此单位使用隐身后场上所有己方的同名武将变为隐身状态": ShadowStealthBondTrait,
            "破坏一个单位后获得那个单位剩下魔": ShadowKillHarvestTrait,
        },
    ))
