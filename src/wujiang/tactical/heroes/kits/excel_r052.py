"""R052 Black Flame Dragon exact source-fragment assembly."""

from wujiang.tactical.heroes.black_flame_dragon import (
    BlackFlameBombSkill, BlackFlameGaleSkill, BlackFlameUltimateReset,
    TotalExterminationSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.area_guard import MultiCellAreaDamageGuardTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r052",
        skill_fragments={
            "烈风（一回合一次；身前2*3；被击中或挡住此技能的单位被尽量弹出区域）": BlackFlameGaleSkill,
            "￥黑炎弹（4*4；半破魔）": BlackFlameBombSkill,
            "EXtermination(一回合一次；投2次硬币，2次都为正则6*6，1次为正则3*3，0次为正不发动并且魔-1.5）": TotalExterminationSkill,
        },
        traits={
            "不同时受范围在一格以上的伤害": MultiCellAreaDamageGuardTrait,
            "普攻后重置大招": BlackFlameUltimateReset,
        },
        attributes={"footprint_width": 2, "footprint_height": 2,
                    "entry_footprint_width": 2, "entry_footprint_height": 2},
    ))
