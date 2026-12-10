"""Exact source-row assembly for R102 恶灵骑士."""

from wujiang.tactical.heroes.corpse_knight import (
    CorpseCardSkill, CorpseSoldierSkill, LargeDrainManaSkill,
    RottenFeastSkill, ZombieHorse, ZombieHorseSkill, ZombieHorseStart,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r102",
        skills={"僵尸马": ZombieHorseSkill,
                "吸魔": LargeDrainManaSkill,
                "腐尸兵": CorpseSoldierSkill,
                "腐烂之宴": RottenFeastSkill,
                "腐尸牌": CorpseCardSkill},
        extra_trait_factories=(ZombieHorseStart,),
        attributes={"entry_footprint_width": ZombieHorse.footprint_width,
                    "entry_footprint_height": ZombieHorse.footprint_height},
    ))
