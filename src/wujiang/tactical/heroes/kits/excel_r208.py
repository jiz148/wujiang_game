"""R208 exact source-row possession and detachment kit."""

from wujiang.tactical.heroes.ed_r208 import (
    EdDetachSkill, EdPossessSkill, EdUnchainableActionsTrait,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r208",
        skill_fragments={
            "附体（一回合一次；没有伤害；使用后此单位作为一个道具装备到被击中单位上，拥有此单位作为技能的武将每次使用主动费魔的技能的时候都有1/2几率不费魔，血1/2，并且此单位攻守速+1；“附体”的单位破坏时此单位召唤在原地）": EdPossessSkill,
            "解除附体（一回合一次；不能再使用“附体”的回合使用；召唤到“附体”单位的周围，召唤回合可以行动）": EdDetachSkill,
        },
        traits={"攻击和技能无法被连锁": EdUnchainableActionsTrait},
    ))
