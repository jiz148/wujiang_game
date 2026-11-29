"""R281 source-aligned Mercury forms, division, rescue and singularity."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mercury_hero_r281 import (
    MercuryDivisionTrait, MercuryFormTrait, MercuryFriendlyDamageImmunity,
    MercuryFrogSkill, MercuryHumanSkill,
    MercuryMetalSkill,
)
from wujiang.tactical.heroes.mercury_hero_r281_singularity import MercurySingularitySkill
from wujiang.tactical.heroes.mercury_hero_r281_defense import MercuryDefenseSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r281",
        skill_fragments={
            "人形（开关技能，仅可在每回合开始时使用，一回合一次；使用后获得技能神速，飞跃，锁链，穿刺，保护）": MercuryHumanSkill,
            "蛙型（开关技能，仅可在每回合开始时使用；使用后速-2，每回合一次不费魔飞跃，飞跃后攻击周围5*5的区域）": MercuryFrogSkill,
            "金属形态（开关技能，仅可在每回合开始时使用；攻+1，速-1，守+3）": MercuryMetalSkill,
            "防御水银（一回合一次；被动技能；将周围9*9内己方单位受到普通攻击或技能时瞬间使用，那个单位移动一格，此单位瞬移到那个单位原来的位置）": MercuryDefenseSkill,
            "奇点理论（仅在场上此单位的同名单位数量为奇数且不为1时才能使用；场上所有同名的此单位对周围造成4的伤害，之后在任意同名单位周围满状态召唤一个此单位，破坏场上其他同名单位）": MercurySingularitySkill,
        },
        traits={
            "此单位的开关技能只能同时开一个": MercuryFormTrait,
            "被破坏时将所有能力值-1，满状态重新再原地召唤为两个同名独立武将，并且拥有此单位所有技能和特性": MercuryDivisionTrait,
            "不受到己方伤害": MercuryFriendlyDamageImmunity,
        },
    ))
