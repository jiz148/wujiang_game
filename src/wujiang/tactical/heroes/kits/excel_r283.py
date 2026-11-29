"""Exact source-row assembly for R283 毒蛇。双头蛇."""

from wujiang.tactical.heroes.double_headed_snake import (
    DoubleSnakeBind, DoubleSnakeBite, DoubleSnakePointMana,
    DoubleSnakeVenomGuard, DoubleSnakeVenomHit, DoubleSnakeVenomSpeed,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.snake_king import SnakeAttackCadence


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r283",
        skills={"蛇的狂咬": DoubleSnakeBite, "捆绑": DoubleSnakeBind},
        traits={
            "被击中的单位被放置一个剧毒计数点，毒蛇计数点不会在此单位破坏时消失": DoubleSnakeVenomHit,
            "此单位速+身上剧毒计数点的数量": DoubleSnakeVenomSpeed,
            "拿掉身上一个剧毒计数点，一次伤害无效": DoubleSnakeVenomGuard,
            "每从此单位上拿掉一个人毒蛇计数点，此单位魔+1": DoubleSnakePointMana,
            "攻击次数+包括此单位的此单位周围单位上的毒蛇计数点次数": SnakeAttackCadence,
        },
    ))
