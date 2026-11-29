"""R278 exact source-row kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.invisible_assassin import (
    AssassinSmokeSkill, AssassinSoulEnemySkill, AssassinUltimateSkill,
    BlinkAssaultSkill, UnusedAttackStealth,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r278",
        skill_fragments={
            "烟雾(2轮一次；范2，3*3区域内所有对方单位无法使用主动技能，攻击仅有1/2机率命中；破魔；2轮)": AssassinSmokeSkill,
            "净魂【0.5(范4，没有伤害；使一单位2轮速减为1，破魔；如果击中己方单位则移除其所有负面效果)": AssassinSoulEnemySkill,
            "闪烁突袭(一回合一次，瞬移到周围11*11范围内的单位周围，之后如果是敌方单位则对其造成2次普通攻击)": BlinkAssaultSkill,
            "绝杀秘技（随时使用，4轮一次，持续2轮，从原有位面消失，并在每个进攻回合对周围7*7造成2次攻击）": AssassinUltimateSkill,
        },
        traits={"不攻击的回合结束时，隐身": UnusedAttackStealth},
    ))
