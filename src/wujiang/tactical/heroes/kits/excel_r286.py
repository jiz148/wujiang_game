"""Exact source-row kit for R286 毒蛇神。篾尔多斯."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.serpent_god import (
    BlackSnakeDisease, SnakeLegacy, SnakePointGuard, SnakeRebirth,
    SnakeTurnPoint, SummonGreatSnake,
)
from wujiang.tactical.heroes.snake_king import SnakeAttackCadence


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r286",
        skills={"黑蛇病": BlackSnakeDisease, "大蛇": SummonGreatSnake,
                "复生": SnakeRebirth, "毒蛇遗产": SnakeLegacy},
        traits={"每回合开始时对自身放置一个毒蛇计数点": SnakeTurnPoint,
                "去掉身上一个毒蛇计数点，此单位一次伤害无效，并且让天气在下个回合结束前变为“毒蛇沼泽”": SnakePointGuard,
                "攻击次数+包括此单位的此单位周围单位上的毒蛇计数点次数": SnakeAttackCadence},
    ))
