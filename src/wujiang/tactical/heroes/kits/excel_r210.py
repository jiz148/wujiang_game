"""R210 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hot_blood_trident import (
    FlameChargeSkill, HeatedLaughSkill, TridentAIPolicy, TridentPursuitTrait, TridentWideAttackTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r210",
        skill_fragments={
            "火焰冲刺【1（伤害5格，移动到第6格）": FlameChargeSkill,
            "热血狂笑（2轮一次；仍硬币；如果是正面则魔全满）": HeatedLaughSkill,
        },
        traits={
            "攻击周围5*5": TridentWideAttackTrait,
            "被此单位作为攻击或伤害对象2次以上的单位在下个回合结束时受到1/4血的伤害": TridentPursuitTrait,
        },
        ai_policy=TridentAIPolicy(),
    ))
