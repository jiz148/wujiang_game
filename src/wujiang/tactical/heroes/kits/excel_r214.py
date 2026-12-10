"""Exact source-row assembly for R214 太刀斩。猿之助."""

from wujiang.tactical.heroes.common import PassiveEvasionSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.yuanosuke_blades import (
    BellflowerCut, BladeCadence, BladeMagicPierceTrait, LilyCut, RoseCut, ThornCut, WindDemonCut,
    YuanosukeArcAttack,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r214",
        skills={"神斩": RoseCut, "魔斩": ThornCut,
                "天斩": LilyCut, "地斩": BellflowerCut,
                "妖斩": WindDemonCut},
        traits={"每次带有伤害的主动技能被对方单位连锁，增加下个回合不费魔使用回避的次数": BladeCadence,
                "所有技能无视魔免": BladeMagicPierceTrait, "弧形攻击": YuanosukeArcAttack},
        extra_skill_factories=(PassiveEvasionSkill,),
    ))
