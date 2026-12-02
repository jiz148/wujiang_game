"""Exact source-row assembly for R153 墙鬼."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.wall_ghost import (
    WallGhostFormSkill, WallGhostMazeSkill, WallGhostResetTrait,
    WallGhostTerrainTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r153",
        skills={"变身": WallGhostFormSkill, "创造者": WallGhostMazeSkill},
        traits={
            "此单位可在地形中移动但不能停留在地形中": lambda: WallGhostTerrainTrait(forbid_special_landing=True),
            "在穿过墙壁后重置本回合移动次数": WallGhostResetTrait,
        },
    ))
