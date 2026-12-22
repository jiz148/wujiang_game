"""Exact R261 作战骑士 source-row assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.operational_knight import (
    BattleWaltzSkill, IronHorseSkill, IronHorseStartTrait, KingOfRidingSkill,
    OperationalIronHorse, OperationalRiderTargetTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r261",
        skills={"铁皮马": IronHorseSkill,
                "乘骑之王": KingOfRidingSkill, "战场华尔兹": BattleWaltzSkill},
        traits={"此单位的普攻或技能可锁定乘骑在可乘骑单位上的单位，并且破魔":
                OperationalRiderTargetTrait},
        extra_trait_factories=(IronHorseStartTrait,),
        attributes={"entry_footprint_width": OperationalIronHorse.footprint_width,
                    "entry_footprint_height": OperationalIronHorse.footprint_height},
    ))
