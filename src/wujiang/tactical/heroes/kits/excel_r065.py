"""Exact source-row assembly for R065 鹰, including joined 大-pierce fragment."""

from wujiang.tactical.heroes.eagle import EagleSavedSpeedTrait, EagleSkyBondSkill, EagleYashaSkill
from wujiang.tactical.heroes.f_warrior import FLargeManaDrainSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.foundation import LargePierceSkill


class EagleKit(FragmentMappedHeroKit):
    def augment_skills(self, skills):
        # The generated source split the Excel text "穿刺 （大）" into two fragments.
        return [LargePierceSkill() if skill.code == "pierce" else skill for skill in skills]


def install(r) -> None:
    register_hero_kit(EagleKit(
        "excel_r065",
        skill_fragments={
            "吸魔（大）": FLargeManaDrainSkill,
            "夜叉【1（一回合最多使用一次；破魔；无视魔免；被击中后不能移动或使用主动技能或回避；3轮）": EagleYashaSkill,
            "￥天空纽带（范10；只能对直线上最近的己方单位使用，那个单位次回合内增加特性“飞行”，并将那个单位直线尽量移动到此单位周围）": EagleSkyBondSkill,
        },
        traits={"每回合少移动的格数加到速上": EagleSavedSpeedTrait},
    ))
