"""Exact source-row assembly for R233 拥有飞龙血液的男子."""

from wujiang.tactical.heroes.dragon_blood_rider import (
    DragonBloodMountTrait, DragonStrikeSkill, WindRidingSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r233",
        skill_fragments={
            "随风而行（一回合不费魔一次：使使此单位乘骑的单位直线移动等于那个单位速的格数；并对所有穿过的单位造成3的伤害）": WindRidingSkill,
            "￥龙击（仅在场上没有己方“古龙”或“飞龙”武将时时使用；对身前直线4格造成3的破魔伤害；然后移动到第5格；之后攻守速范+2，自然回复，一回合一次；增加技能：远程龙息，震开）": DragonStrikeSkill,
        },
        traits={
            "此单位可以乘骑到任意一个己方“古龙”或“飞龙”武将上，被此单位乘骑的单位全能力＋1，并且自然回复": DragonBloodMountTrait,
        },
    ))
