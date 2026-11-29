"""Exact source-row assembly for R220 弑神者。黑暗蝎尾狮."""

from wujiang.tactical.heroes.dark_manticore import (
    ManticoreDarkClaw, ManticoreGrowth, ManticorePoisonSting,
    ManticoreRebirth, ManticoreResentment,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r220",
        skills={"迁怒": ManticoreResentment,
                "暗之爪": ManticoreDarkClaw,
                "地狱毒刺": ManticorePoisonSting},
        traits={"此单位破坏一个己方单位后攻+1守+1，到8，并且状态全满": ManticoreGrowth,
                "此单位被破坏后，在对方回合结束时，可以选择破坏一个己方单位，在原地召唤": ManticoreRebirth},
    ))
