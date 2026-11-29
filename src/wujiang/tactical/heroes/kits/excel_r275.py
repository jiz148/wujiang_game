"""Exact R275 source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.sea_dragon_creator import (
    DeepSeaJewelSkill, GrandWhirlpoolSkill, PoseidonWaveSkill,
    SeaDragonDeathTrait, SeaDragonRainTrait, SeaDragonSpeedTrait,
)
from wujiang.tactical.heroes.water_mage import WaterMageWaveSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r275",
        skills={
            "深海宝玉": DeepSeaJewelSkill,
            "水波炮": WaterMageWaveSkill,
            "波塞冬之浪": PoseidonWaveSkill,
            "大漩涡": GrandWhirlpoolSkill,
        },
        traits={
            "此单位在场上时天气变为“暴雨”": SeaDragonRainTrait,
            "此单位破坏后所有在天气“大海”中的水属性以外的武将受此单位攻的伤害": SeaDragonDeathTrait,
            "此单位在“大海”中速*3，穿人给予伤害": SeaDragonSpeedTrait,
        },
    ))
