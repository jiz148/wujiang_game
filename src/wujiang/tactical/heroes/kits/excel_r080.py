"""Exact source-fragment assembly for R080 ID变更者."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.identity_changer import (
    AlliedDamageImmunityTrait, CampTransferSkill, ExtraBasicAttackPowerTrait,
    FixedRangeDrainManaSkill, InvoluntaryAttackTrait, RecoilSkill,
    UnlimitedRangeTrait,
)
from wujiang.tactical.heroes.mechanics.foundation import BasicAttackPierceTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r080",
        skill_fragments={
            "吸魔（范3）": FixedRangeDrainManaSkill,
            "反噬【2（一回合最多使用一次；直到回合结束前攻+2）": RecoilSkill,
            "阵营转移【5（将此单位的控制权交给对方）": CampTransferSkill,
        },
        traits={
            "普攻伤害+1": ExtraBasicAttackPowerTrait,
            "范围无限": UnlimitedRangeTrait,
            "不会受到己方伤害": AlliedDamageImmunityTrait,
            "除比比赛第一回合以外，每回合开始时必定攻击离此单位最近的己方单位": InvoluntaryAttackTrait,
            "普攻破魔": BasicAttackPierceTrait,
        },
    ))
