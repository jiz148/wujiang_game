"""Exact source-row assembly for R388 风之城的狙击手。炮虫."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.wind_city_sniper import (
    AssistedFlightTrait, HardBulletSkill, InsectLiberationMoveSkill, WingGustSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r388",
        skills={
            "硬质子弹": HardBulletSkill,
            "振翅起风": WingGustSkill,
            "虫之解放": InsectLiberationMoveSkill,
        },
        traits={
            "因为此单位以外的己方单位的技能被位移之后，直到下个己方回合结束前攻守速+1": AssistedFlightTrait,
        },
    ))
