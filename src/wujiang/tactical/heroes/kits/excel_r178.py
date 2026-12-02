"""Exact source-row assembly for R178 六武冢。斩次."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.zanci import (
    ZanciAIPolicy, ZanciAmbushSkill, ZanciBlockedRecoilTrait, ZanciClanTrait, ZanciTimeStopSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r178",
        skills={"六武冢的奇袭": ZanciAmbushSkill,
                "六武冢的时停": ZanciTimeStopSkill},
        traits={
            "挡住此单位攻击的单位被尽量推离此单位2格，并且直到下个回合结束前不能攻击或使用主动技能": ZanciBlockedRecoilTrait,
            "在“紫炎的霞城”天气中此单位普攻半破魔 如果周围11*11之内有名字里带有“六武冢”“紫炎”的单位，速+1，那个单位受到被破坏的伤害时，此单位可代替受到伤害": ZanciClanTrait,
        },
        ai_policy=ZanciAIPolicy(),
    ))
