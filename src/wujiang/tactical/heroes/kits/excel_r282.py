"""Exact source-row kit for R282 毒蛇王。维诺."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.snake_king import (
    PoisonMarshSkill, SnakeAttackCadence, SnakeDefenseTrait, SnakeFang,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r282",
        skills={"毒蛇之牙": SnakeFang, "剧毒沼泽": PoisonMarshSkill},
        traits={"此单位周围7*7的除名字里带有“毒蛇”的单位守-毒蛇计数点的数量，到1，对魔免有效": SnakeDefenseTrait,
                "攻击次数+包括此单位的此单位周围单位上的毒蛇计数点次数": SnakeAttackCadence},
    ))
