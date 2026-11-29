"""R265 exact source-row Leopard King kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.leopard_king_r265 import (
    LeopardBeastSeparationSkill, LeopardDistanceGuardTrait,
    LeopardHighSpeedSkill, LeopardLotusSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r265",
        skill_fragments={
            "高速移动（开关技能，一回合一次，仅可在回合开始时使用；范-1， 速+3）": LeopardHighSpeedSkill,
            "￥王者的莲坐（速-3，攻+1，守+2，然后如果有被破坏的名字里带有“豹头人”的武将，则召唤到周围）": LeopardLotusSkill,
            "兽性分离（一回合一次；仅能在回合开始时使用；复制一个此单位；场上存在此单位的复制体时此单位不能使用“兽性分离”以外的技能；使用此技能时场上有此单位的复制体时则只选择一个本体留下，其余破坏；此单位召唤的复制体在当回合可以行动）": LeopardBeastSeparationSkill,
        },
        traits={
            "此单位受到的远程伤害-1，近战伤害有一半概率无效": LeopardDistanceGuardTrait,
        },
    ))
