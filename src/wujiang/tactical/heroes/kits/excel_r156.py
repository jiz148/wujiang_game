"""R156 exact source-row kit for the answered Hisoka design."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hisoka_completion import (
    HisokaCircusMirageSkill, HisokaEnemyTurnTrait, HisokaNarakaSkill, HisokaThreadSkill,
)
from wujiang.tactical.heroes.hisoka_r156 import HisokaPokerBombSkill, HisokaStickySkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r156",
        skill_fragments={
            "粘着力（一回合一次；范6；没有伤害；被击中的单位3轮不能移动）": HisokaStickySkill,
            "扑克炸弹（一回合一次；没有伤害；被此技能击中后直到下个那个单位的回合开始前无法使用被动技能）": HisokaPokerBombSkill,
            "牵线（一回合一次；没有伤害；被击中的单位移动3格）": HisokaThreadSkill,
            "奈落（一回合一次；在当前范内没有单位的地方放置一格陷阱；陷阱对己方回合结束时停留在此区域的单位以西索当前攻为伤害值造成破魔伤害，伤害来源是陷阱；被击中单位直到下个本人回合开始前不能移动和使用带有位移的技能；陷阱触发后消失）": HisokaNarakaSkill,
            "马戏幻影（3轮一次；复制一个此单位；魔共用；3轮结束时，如果场上还存在2个此单位，则选择一个破坏）": HisokaCircusMirageSkill,
        },
        traits={
            "此单位可以在对方回合任意时间点和位置连锁一次移动，和根据回合技能数使用不费魔的技能": HisokaEnemyTurnTrait,
        },
    ))
