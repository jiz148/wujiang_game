"""Exact source-row assembly for R284 毒蛇。巨蟒."""

from wujiang.tactical.heroes.giant_python import (
    PythonBigFang, PythonDamageMana, PythonPoisonSpread,
    PythonVenomArmor, PythonVenomLoss,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.snake_king import SnakeAttackCadence


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r284",
        skills={"大牙": PythonBigFang, "毒性扩散": PythonPoisonSpread},
        traits={"此单位守+1自身剧毒计数点的数量": PythonVenomArmor,
                "每次收到伤害自身的剧毒计数点-1": PythonVenomLoss,
                "每次受到伤害魔+1": PythonDamageMana,
                "攻击次数+包括此单位的此单位周围单位上的毒蛇计数点次数": SnakeAttackCadence},
    ))
