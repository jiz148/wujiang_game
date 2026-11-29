"""R297 exact source-row kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.sand_king_r297 import (
    SandKingDeathReprisal, SandKingDrainAura, SandKingGustSkill,
    SandKingInducementSkill, SandKingSameTravelSkill, SandKingVoidFlowSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r297",
        skill_fragments={
            "巨蝎的突风【0.5（使用后每个进攻回合结束时对周围单位造成3的破魔伤害；3轮；在3轮内周围包括此单位所在的区域天气变为“沙尘”）": SandKingGustSkill,
            "死灵的引诱（一回合一次，破魔，对周围11*11内任意单位使用使那个单位在15*15的范围内移动4格）": SandKingInducementSkill,
            "虚无的沙流（5轮一次；身前5*5；破魔；被击中单位不能移动或使用位移技能，4轮；之后每个己方回合结束后所有在之内5*5之内的对方武将受到破魔的吸魔效果）": SandKingVoidFlowSkill,
            "￥同旅（破魔；没有伤害；被击中后的单位被放置一个“沙王记数点“）": SandKingSameTravelSkill,
        },
        traits={
            "此单位被来自己方单位以外的伤害破坏后周围15*15内带有“沙王记数点”的武将在之后被破坏": SandKingDeathReprisal,
            "每个己方回合结束后对周围11*11内所有对方武将发动破魔的吸魔效果，此效果不与“虚无的沙流”的效果叠加": SandKingDrainAura,
        },
        attributes={"footprint_width": 2, "footprint_height": 2,
                    "entry_footprint_width": 2, "entry_footprint_height": 2},
    ))
