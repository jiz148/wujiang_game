"""Exact source-row R115 kit; all portal behavior stays on its objects."""

from wujiang.tactical.heroes.dimension_walker import (
    GravityVoid, IdleManaRecovery, LargePortalSummonSkill,
    PortalSummonSkill, TemporaryMobility, WalkerLargePierce, WalkerTeleport,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r115",
        skill_fragments={
            "传送点【0.5（攻0守1速5；可以隐身一次）": PortalSummonSkill,
            "传送【0.5（一回合一次可以不费魔使用；移动到一个传送点旁边；随时使用）": WalkerTeleport,
            "穿刺（大）【1": WalkerLargePierce,
            "巨力空洞（每个“传送点”周围7*7的对方单位受到一下破魔效果：最短距离移动到传送点周围，并且2轮不能移动）": GravityVoid,
            "￥￥大传送点（守无限；给予周围的单位以下技能:一回合一次，移动到另一个“大传送点”周围）": LargePortalSummonSkill,
            "临时移动装置（一回合一次；仅能对传送点周围的出此单位外的己方单位使用；那个单位瞬移到另外一个传送点周围）": TemporaryMobility,
        },
        traits={"在不行动的回合，魔+1": IdleManaRecovery},
    ))
