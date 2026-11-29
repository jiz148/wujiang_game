"""R060 exact source-row Abyss kit."""

from wujiang.tactical.engine.core import Stats
from wujiang.tactical.heroes.abyss_r060 import (
    AbyssArcaneVoidSkill, AbyssBlackHoleSkill, AbyssDualAttackMarker,
    AbyssManaNineTrait, AbyssShadowShiftSkill,
    AbyssSquareAttackTrait,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


class AbyssKit(FragmentMappedHeroKit):
    def base_stats(self, source_stats: Stats) -> Stats:
        return Stats(source_stats.attack, source_stats.defense, source_stats.speed,
                     source_stats.attack_range, 9)


def install(r) -> None:
    register_hero_kit(AbyssKit(
        "excel_r060",
        skill_fragments={
            "黑洞（2魔以上，含2魔，使出？*？的范围攻击；半破魔；破坏地形）": AbyssBlackHoleSkill,
            "奥数虚空（一回合一次；周围5*5；没有伤害；吸魔；破魔)": AbyssArcaneVoidSkill,
            "暗影移形（移动5格；之后魔变为5；结束当前回合）": AbyssShadowShiftSkill,
        },
        traits={"双向攻击": AbyssDualAttackMarker,
                "攻击2*2": AbyssSquareAttackTrait,
                "魔上限9": AbyssManaNineTrait},
    ))
