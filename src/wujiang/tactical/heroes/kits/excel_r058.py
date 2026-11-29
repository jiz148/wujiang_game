"""Exact source-fragment assembly for R058 凤凰."""

from wujiang.tactical.heroes.asura import AsuraSkillDamageImmunityTrait
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.phoenix import (
    PhoenixAshesSkill, PhoenixFireDescent, PhoenixGargoyleSkill,
    PhoenixManaReserve, PhoenixRebirthSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r058",
        skills={
            "殆尽": PhoenixAshesSkill,
            "新生": PhoenixRebirthSkill,
            "石像鬼": PhoenixGargoyleSkill,
            "火焰降临": PhoenixFireDescent,
        },
        traits={
            "魔上限15": PhoenixManaReserve,
            "不受到技能伤害": AsuraSkillDamageImmunityTrait,
        },
    ))
