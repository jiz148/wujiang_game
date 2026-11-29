"""Exact source-row assembly for 娜迦."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.naga import (
    MermaidForkSkill, NagaAreaAttackTrait, NagaCounterSealTrait,
    NagaMagicShieldSkill, NagaQuietTurnManaTrait, NagaSeaRecoveryTrait,
    NagaWaterWaveSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r268",
        skills={
            "水波": NagaWaterWaveSkill,
            "人鱼之叉": MermaidForkSkill,
            "魔法盾": NagaMagicShieldSkill,
        },
        traits={
            "攻击或技能此单位的单位在下个进攻回合不能移动，攻击，使用技能，此单位破坏后仍然有效": NagaCounterSealTrait,
            "此单位攻击周围7*7内所有对方单位": NagaAreaAttackTrait,
            "在不使用“人鱼之叉”的回合结束时魔+1": NagaQuietTurnManaTrait,
            "在“大海”中守+1，自然回血": NagaSeaRecoveryTrait,
        },
    ))
