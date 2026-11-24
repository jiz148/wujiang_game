"""R189 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.quick_strawman import (
    AutumnHarvestSkill, CornBombSkill, QuickStrawmanManaTrait, QuickStrawmanTurnTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r189",
        skill_fragments={
            "￥丰收之秋（攻＋1，速+1，范－2，到1）": AutumnHarvestSkill,
            "玉米炸弹（3轮一次；2*2；没有伤害；破魔；被击中单位不能移动，持续回合为投骰子的点数*2）": CornBombSkill,
        },
        traits={
            "此单位受到伤害后，当回合结束": QuickStrawmanTurnTrait,
            "每次造成伤害后，魔+1": QuickStrawmanManaTrait,
        },
    ))
