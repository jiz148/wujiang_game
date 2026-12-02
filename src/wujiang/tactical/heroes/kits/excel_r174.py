"""Exact source-row assembly for R174 千年蝎."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.soul_wraith import AttackManaDrainTrait
from wujiang.tactical.heroes.millennium_scorpion import (
    ScorpionAIPolicy, ScorpionDigSkill, ScorpionEyeSkill, ScorpionHeroKillTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r174",
        ai_policy=ScorpionAIPolicy(),
        skill_fragments={
            "挖地【0.5（隐身，速＋2）": ScorpionDigSkill,
            "千年眼（3轮一次；破魔，无法被回避；没有伤害；被击中单位从以下效果中选择一个应用在其身上：1.向此单位宣言的方向直线尽量移动5格，2.速-3，到1；3轮）": ScorpionEyeSkill,
        },
        traits={
            "此单位破坏其他武将后可每回合多攻击一次": ScorpionHeroKillTrait,
            "普攻吸魔": AttackManaDrainTrait,
        },
    ))
