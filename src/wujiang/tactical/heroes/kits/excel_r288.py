"""R288 exact source-fragment kit."""

from wujiang.tactical.heroes.anubis import GoldenCabinetSkill, SkySandstormSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.source_flyover import source_named_flyover


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r288",
        skills={"飞越": source_named_flyover,
                "阿奴比斯的黄金柜": GoldenCabinetSkill,
                "天神的狂沙": SkySandstormSkill},
    ))
