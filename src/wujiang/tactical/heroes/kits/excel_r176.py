"""R176 source-fragment kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.sea_emperor import (
    AtlantisSkill, SeaEmperorFreeSkillTrait, SeaEmperorWaveSkill,
    SeaSpineFishSkill, WaterDragonBombSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r176",
        skills={
            "水波炮［2": SeaEmperorWaveSkill,
            "海刺鱼［1": SeaSpineFishSkill,
            "水龙弹": WaterDragonBombSkill,
            "亚特兰蒂斯": AtlantisSkill,
        },
        traits={"此单位在天气只有“大海”中每个己方回合不费魔使用一次费魔的技能": SeaEmperorFreeSkillTrait},
    ))
