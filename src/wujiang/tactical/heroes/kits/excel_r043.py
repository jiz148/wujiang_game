"""R043 exact source-fragment assembly."""

from wujiang.tactical.heroes.drill_armored_rat import DrillRatAIPolicy, DrillUndergroundSkill, RatChainTrait
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r043",
        ai_policy=DrillRatAIPolicy(),
        skill_fragments={
            "钻地【1（使用后2轮无敌，并且不能移动，每个进攻回合结束时移动5格，第三个进攻回合开始时攻击周围7*7之内的一个单位；破魔；攻击后移动到攻击对象身边）": DrillUndergroundSkill,
        },
        traits={
            "此单位攻击的对象在连锁计算时特性计算为“无”": RatChainTrait,
        },
    ))
