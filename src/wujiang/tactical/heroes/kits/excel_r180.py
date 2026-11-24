"""Exact source-row assembly for R180 六武冢。矢一."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.wall_ghost import WallGhostResetTrait, WallGhostTerrainTrait
from wujiang.tactical.heroes.yaichi import YaichiClanTrait, YaichiTeleport, YaichiWoodBow


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r180",
        skills={"瞬移": YaichiTeleport, "六武冢的木弓": YaichiWoodBow},
        traits={
            "移动穿越地形": WallGhostTerrainTrait,
            "穿越地形后移动次数重置": WallGhostResetTrait,
            "在“紫炎的霞城”天气中“六武冢的木弓”变为每回合一次 如果周围11*11之内有名字里带有“六武冢”“紫炎”的单位魔+1，那个单位受到被破坏的伤害时，此单位可代替受到伤害": YaichiClanTrait,
        },
    ))
