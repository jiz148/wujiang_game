"""Exact source-row assembly for R232 hard shell dragon."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hard_shell_dragon import (
    ArmorTradeSkill, ArmorTradeTrait, DragonDanceSkill,
    EarthDragonRageSkill, EarthDragonRageTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r232",
        skills={"龙之舞": DragonDanceSkill, "地龙之怒": EarthDragonRageSkill},
        traits={"占4格": EarthDragonRageTrait,
                "此单位可以守－1，额外移动和攻击一次": ArmorTradeTrait},
        extra_skill_factories=(ArmorTradeSkill,),
        attributes={"footprint_width": 2, "footprint_height": 2},
    ))
