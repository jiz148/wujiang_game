"""Exact source-row assembly for R145 突袭者."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.raider import RaiderDustClawSkill, RaiderSphinxClawSkill, RaiderStealthSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r145",
        skills={"隐身": RaiderStealthSkill},
        skill_fragments={
            "尘埃之爪（一回合一次；伤2格）": RaiderDustClawSkill,
            "斯芬克斯之爪（2轮一次；破魔；无视魔免；对方宣言此单位下个己方回合结束时剩余的魔量，当下个此单位进攻回合结束时此单位剩余魔量与宣言不符，则那个单位受到以下破魔并无视魔免的效果：伤5，魔-5）": RaiderSphinxClawSkill,
        },
    ))
