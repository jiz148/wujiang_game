"""Exact source-row assembly for R087 李〇."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.li_zero import (
    BondStrike, FriendshipStrike, HiphopGestureSkill, LiZeroFlightTrait,
    LiZeroPotionTrait, LoveStrike, TalkShowSkill, Yuan4Skill,
)
from wujiang.tactical.heroes.mechanics.mana_recovery import NaturalManaRecoveryTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r087",
        skills={
            "友情一击": FriendshipStrike,
            "爱情一击": LoveStrike,
            "基情一击": BondStrike,
            "TALKSHOW": TalkShowSkill,
            "YUAN4~~~": Yuan4Skill,
            "嘻哈手势": HiphopGestureSkill,
        },
        traits={
            "飞行，自然回魔": LiZeroFlightTrait,
            "曾经31岁单身，自带哥布林的秘药，进场时自带2个魔力点，场上有肌肉.介明.张的时候飞行特性无效": LiZeroPotionTrait,
        },
        extra_trait_factories=(NaturalManaRecoveryTrait,),
    ))
