"""Exact source-row assembly for R073 Xilai."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.incompetent_king import (
    XilaiAngerSkill, XilaiDamageSkillRenewal, XilaiDivineQiSkill,
    XilaiGreatStrengthSkill, XilaiKingsWaySkill, XilaiPointHarvest,
    XilaiTwinDragonSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r073",
        skills={
            "神气": XilaiDivineQiSkill,
            "双腔龙": XilaiTwinDragonSkill,
            "王道": XilaiKingsWaySkill,
            "愤怒": XilaiAngerSkill,
            "怪力": XilaiGreatStrengthSkill,
        },
        traits={
            "每次使用带有伤害的主动技能后重置移动和攻击次数": XilaiDamageSkillRenewal,
            "每次受到伤害魔力点+1": XilaiPointHarvest,
        },
    ))
