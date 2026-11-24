"""Exact source-row assembly for R072 操作手。侠客."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.operator_xiake import (
    ElectronicRipple, XiakeAIPolicy, XiakeCapture, XiakePierce,
    XiakeStationaryPierce,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r072",
        skills={"电子波纹": ElectronicRipple, "穿刺": XiakePierce},
        traits={
            "此单位对对方单位造成1/8以上伤害并没有破坏对方的情况下，对方魔归零，守+3，并得到该单位控制权，5轮后回合结束时该单位破坏，对被骑乘的单位和李yuan无效": XiakeCapture,
            "在未位移的回合普攻破魔": XiakeStationaryPierce,
        },
        ai_policy=XiakeAIPolicy(),
    ))
