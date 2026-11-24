"""Exact source-row assembly for R309 捕食者。鳄鱼."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.foundation import BasicAttackPierceTrait
from wujiang.tactical.heroes.predator_crocodile import (
    CrocodileDominion, CrocodileHookPrey, CrocodilePresenceTrait,
    CrocodileRage, CrocodileSolitaryTrait, CrocodileSweep,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r309",
        skills={"狂挥": CrocodileSweep, "巨鳄之怒": CrocodileRage,
                "夺命勾爪": CrocodileHookPrey, "唯我独尊": CrocodileDominion},
        traits={"普攻破魔": BasicAttackPierceTrait,
                "每回合开始时周围7*7内没有非友军单位时，那回合速*2": CrocodileSolitaryTrait,
                "此单位周围的对方单位使用的“回避”不会有位移效果": CrocodilePresenceTrait},
        attributes={"footprint_width": 2, "footprint_height": 2,
                    "entry_footprint_width": 2, "entry_footprint_height": 2},
    ))
