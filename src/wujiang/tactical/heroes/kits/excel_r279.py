"""R279 exact source-row kit."""

from wujiang.tactical.heroes.goblin_emperor_r279 import (
    GoblinCustodySkill, GoblinEliteSkill, GoblinEmperorBegSkill,
    GoblinRaidSkill, GoblinTaxSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r279",
        skill_fragments={
            "哥布林突袭部队（一回合一次，召唤2个；攻4守2速5范1；攻击以后破坏，通过此效果破坏后“哥布林皇帝”魔力点+1）": GoblinRaidSkill,
            "哥布林精英部队（魔力点-2发动；攻4守5速4范1）": GoblinEliteSkill,
            "通行税（开关技能；一回合一次，仅可在回合开始时使用；使用后场上所有名字里带有“哥布林”的己方单位周围5*5的敌方单位移动的同时血*1/2）": GoblinTaxSkill,
            "收押（开关技能；一回合一次，仅可在回合开始时使用；使用后场上所有名字里带有“哥布林”的己方单位周围5*5的敌方单位使用主动技能以后将在3轮内不能使用同样的技能）": GoblinCustodySkill,
            "求饶（2轮一次；对方攻击或技能时使用；对方攻击或技能无效，视为没用攻击或技能，并且增加一次移动机会；在此回合结束前无法对此单位攻击技能）": GoblinEmperorBegSkill,
        },
    ))
