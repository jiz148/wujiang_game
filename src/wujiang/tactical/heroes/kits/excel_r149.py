"""R149 的龙鹰、熔岩点与悲歌专属对象。"""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.lava_valley_rider import (
    LavaBasicHit, LavaDetonateSkill, LavaDragonHawk, LavaHawkStartTrait, LavaSadSongSkill,
    LavaSpraySkill, SummonLavaHawkSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r149",
        skills={"龙鹰": SummonLavaHawkSkill, "熔岩喷射": LavaSpraySkill,
                "悲歌": LavaSadSongSkill,
                "引爆熔岩": LavaDetonateSkill},
        traits={"被此单位和此单位的召唤物普攻的单位直到下个回合结束前守-1，到1": LavaBasicHit},
        extra_trait_factories=(LavaHawkStartTrait,),
        attributes={"entry_footprint_width": LavaDragonHawk.footprint_width,
                    "entry_footprint_height": LavaDragonHawk.footprint_height},
    ))
