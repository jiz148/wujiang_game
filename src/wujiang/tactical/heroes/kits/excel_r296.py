"""R296 hidden partial kit; unresolved wall creation and impact remain excluded."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.scrap_collector_r296 import (
    MagneticChainSkill, MagneticKnockSkill, MagneticMoveSkill, MagneticShieldSkill, MagneticWallAttackBreak, MagneticWallDamageGuard, MagneticWallSkill,
    ScrapCollectorEndTurnAura, ScrapForceSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r296",
        skill_fragments={
            "磁铁墙（一回合不费魔一次，召唤“磁铁墙”：攻0守5速0范1，被视为地形）": MagneticWallSkill,
            "磁力移动（一回合不费魔一次，可在对方回合使用；可在任意时间使用；瞬移到己方任意“磁铁墙”周围）": MagneticMoveSkill,
            "废品原力（2轮一次；在身前8*8范围内没有单位的地方任意召唤“磁铁墙”）": ScrapForceSkill,
            "磁力护罩（一回合不费魔使用一次；破坏周围一个己方“磁铁墙”下回合内的下一次伤害无效）": MagneticShieldSkill,
            "磁力铁链（一回合不费魔使用2次直线移动到5格内最近的单位周围）": MagneticChainSkill,
            "磁力敲打（2轮一次；仅能对“磁铁墙”使用，那个“磁铁墙”向此单位反方向移动5格直到碰到单位，停下并造成伤害）": MagneticKnockSkill,
        },
        traits={
            "此单位在“磁铁墙”周围不受到除普攻，技能以外的伤害": MagneticWallDamageGuard,
            "回合结束时此单位周围的对方单位受到1的技能伤害（对方可以对此伤害使用被动技能）": ScrapCollectorEndTurnAura,
            "攻击此单位召唤的“磁铁墙”后那个“磁铁墙”直接破坏": MagneticWallAttackBreak,
        },
    ))
