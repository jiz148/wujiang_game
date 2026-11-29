"""R114 exact source-row kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.star_r114 import (
    StarCosmicDragonSkill, StarDragonMovePolicy, StarInjuryTrait, StarStepSkill,
    StarMeteorSkill, StarPhantomDragonSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r114",
        skill_fragments={
            "流星【2（6格）": StarMeteorSkill,
            "星辰步（3轮一次；本回合可以移动2次）": StarStepSkill,
            "￥宇宙飞龙。星辰（魔力点-5才能使用；能力值与特性变为：攻4守5速8范3魔0；占2*2；飞行；每位移2格以上，如果原来位置没有单位，就会在原来的位置召唤一个分身；此单位召唤的分身数在每个对方回合结束时清零；对移动经过的单位给予4的伤害;移动经过的对方单位给予以下破魔效果：下个进攻回合不能使用主动技能）": StarCosmicDragonSkill,
            "￥幻影巨龙。星辰（3轮；使此单位的分身数不会清零）": StarPhantomDragonSkill,
        },
        traits={
            "周围7*7有单位（包括此单位）受到伤害时，魔力点+1": StarInjuryTrait,
        },
        ai_policy=StarDragonMovePolicy(),
    ))
