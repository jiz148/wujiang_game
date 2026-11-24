"""Exact source assembly for R110 Steel Monk."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.steel_monk import (
    DoomsdayShooterSkill, GratingCannonSkill, HeatSniperSkill, HeroReturnSkill,
    MarbleGunSkill, PhantomBulletSkill, SteelMonkBodyTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r110",
        skills={
            "魔法弹珠机枪": MarbleGunSkill,
            "热力重狙": HeatSniperSkill,
            "光栅炮": GratingCannonSkill,
            "幻象弹": PhantomBulletSkill,
            "末世的死亡射手": DoomsdayShooterSkill,
            "英雄归来": HeroReturnSkill,
        },
        traits={"占4格": SteelMonkBodyTrait},
        attributes={"footprint_width": 2, "footprint_height": 2,
                    "entry_footprint_width": 2, "entry_footprint_height": 2},
    ))
