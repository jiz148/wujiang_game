"""R235 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.electronic_tripod_fish import (
    ElectricPulseSkill, TripodReturnTrait, TripodSelfDestructSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r235",
        skill_fragments={
            "电器脉冲（一回合一次；移动5格）": ElectricPulseSkill,
            "自爆（对周围5*5造成5的半破魔伤害，然后破坏）": TripodSelfDestructSkill,
        },
        traits={
            "此单位被从被破坏的状态召唤到场上时攻守范＋2，到4": TripodReturnTrait,
        },
    ))
