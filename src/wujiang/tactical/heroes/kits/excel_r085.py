"""Exact source-row R085 kit; private wager and sketch stay hero-owned."""

from wujiang.tactical.engine.core import Stats
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mind_reader_mana import (
    ManaDamageSourceImmunity, ManaMindReadSkill, ManaMountedRiderSkills,
    ManaNineMana, ManaThoughtSketchSkill,
)


class ManaKit(FragmentMappedHeroKit):
    def base_stats(self, source_stats: Stats) -> Stats:
        return Stats(source_stats.attack, source_stats.defense, source_stats.speed,
                     source_stats.attack_range, 9)


def install(r) -> None:
    register_hero_kit(ManaKit(
        "excel_r085",
        skills={"读心术": ManaMindReadSkill, "思想速写": ManaThoughtSketchSkill},
        traits={"魔上限9": ManaNineMana,
                "此单位的技能可以对坐骑上的单位使用": ManaMountedRiderSkills,
                "不受到攻击和技能以外的伤害": ManaDamageSourceImmunity},
    ))
