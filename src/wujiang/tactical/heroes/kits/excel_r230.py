"""Exact source-row assembly for R230 Seahorse Knight."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.seahorse_knight import SeaSpearSkill, SeahorseCopySkill, SeahorseSeaTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r230",
        skills={"海神刺": SeaSpearSkill, "复制": SeahorseCopySkill},
        traits={"此单位在“大海”中速＋2，在“大海”中大招3轮使用一次": SeahorseSeaTrait},
    ))
