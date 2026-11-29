"""R287 exact source fragments and their owning battle objects."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.source_flyover import source_named_flyover
from wujiang.tactical.heroes.flame_hero_r287 import (
    FlameFlyingFistSkill, FlameFlyoverSkill, FlameHeroAuraTrait,
    FlameHeroFormSkill, FlameHeroUltimateResetTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r287",
        skills={"飞越": source_named_flyover},
        skill_fragments={
            "飞拳（范6；一回合2次；选择一个位置召唤“飞拳”（攻3守无限速0范1） ，并且给予召唤单位到此单位之间所有单位召唤位置到此单位之间距离的伤害；使用时必须有位置召唤；在场上已经存在此单位召唤的“飞拳”时使用此技能后；使用此技能以后“飞拳”破坏并且给予与此单位之间伤害）": FlameFlyingFistSkill,
            "¥火焰飞越（飞越；并给予与原来位置之间伤害，每回合对一个单位只能造成一次伤害）": FlameFlyoverSkill,
            "炎人。变形（开关技能；一回合一次，仅可在回合开始时使用；攻-3，速+3）": FlameHeroFormSkill,
        },
        traits={
            "此单位周围的单位在回合结束时受到4的伤害": FlameHeroAuraTrait,
            "每次对对方武将造成伤害，大招重置": FlameHeroUltimateResetTrait,
        },
    ))
