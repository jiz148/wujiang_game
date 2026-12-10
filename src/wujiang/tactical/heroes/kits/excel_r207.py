"""Exact source-fragment assembly for R207 Kamp."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.kamp import (
    KampAIPolicy, KampAftershock, KampChainLightning, KampLightningBlast, KampMeleeDouble,
    KampThunderSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r207",
        skills={
            "雷电爆破": KampLightningBlast,
            "电闪雷鸣": KampThunderSkill,
            "闪电链": KampChainLightning,
        },
        traits={
            "近身攻击时可对一个单位攻击2次": KampMeleeDouble,
            "每次攻击或使用技能后对周围7*7造成1/16血量伤害": KampAftershock,
        },
        ai_policy=KampAIPolicy(),
    ))
