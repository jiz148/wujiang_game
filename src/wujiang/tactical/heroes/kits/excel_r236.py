"""R236's exact source-row kit."""

from wujiang.tactical.heroes.giant_knight_r236 import AncientMagnitudeSkill
from wujiang.tactical.heroes.giant_knight_completion import (
    GiantFourCellAttack, GiantRockHorseSkill, GiantUltimateResetTrait,
    MountainAxe, MountainCollapseSlash, SuperLargePierceSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r236",
        skill_fragments={
            "岩石巨马（守7速4；占2*3；飞行）": GiantRockHorseSkill,
            "穿刺（超大）": SuperLargePierceSkill,
            "山崩地裂斩（2轮一次；2*5）": MountainCollapseSlash,
            "¥远古震级（伤害一周；半破魔；伤害为骰子的点数;此单位为乘骑状态时，伤害范围为乘骑的召唤物一周）": AncientMagnitudeSkill,
            "劈山斧（一回合一次；4格；破坏地形；无视魔免）": MountainAxe,
        },
        traits={
            "攻击4格": GiantFourCellAttack,
            "此单位和此单位乘骑的召唤物每次受到技能或普攻伤害后都有一半几率重置大招": GiantUltimateResetTrait,
        },
        attributes={"footprint_width": 2, "footprint_height": 2,
                    "entry_footprint_width": 2, "entry_footprint_height": 3},
    ))
