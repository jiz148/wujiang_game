"""Exact source-row assembly for R387 风之城的守门人。盾虫."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.wind_city_gate import (
    CarapaceExpandSkill, InsectLiberationGuardSkill, WindGateAssistedTrait,
    WindGateShotTrait, WindGateTerrainTrait,
)
from wujiang.tactical.heroes.wind_city_sniper import WingGustSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r387",
        skills={
            "甲片膨胀": CarapaceExpandSkill,
            "振翅起风": WingGustSkill,
            "虫之解放": InsectLiberationGuardSkill,
        },
        traits={
            "此单位被视为地形，己方的远程攻击可以穿过此单位": WindGateTerrainTrait,
            "己方飞行单位的远程攻击穿过此单位后伤害+1": WindGateShotTrait,
            "因为此单位以外的己方单位的技能效果被位移之后，直到下个己方回合结束前，此单位攻+2，守+2": WindGateAssistedTrait,
        },
        attributes={
            "standable_terrain": property(lambda unit: not unit.innate_traits_suppressed()),
            "is_terrain": property(lambda unit: not unit.innate_traits_suppressed()),
            "allows_terrain_skill_displacement": True,
        },
    ))
