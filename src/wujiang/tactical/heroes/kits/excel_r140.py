"""R140 exact source-row area attack, vacuum storage and release kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.xiaoyue_r140 import (
    XiaoyueChainPunishmentTrait, XiaoyueNoStealthTrait, XiaoyueSquareAttackTrait,
)
from wujiang.tactical.heroes.xiaoyue_vacuum import XiaoyueReleaseSkill, XiaoyueVacuumSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r140",
        skill_fragments={
            "吸尘器（一回合一次；5*10；直到下回合结束时储存此范围内武将的主动技能；破魔；无法被回避；无视魔免）": XiaoyueVacuumSkill,
            "放出（一回合5次；在进攻的回合使用；将储存的技能不费魔使用出来）": XiaoyueReleaseSkill,
        },
        traits={
            "此单位不能隐身": XiaoyueNoStealthTrait,
            "攻击2*2": XiaoyueSquareAttackTrait,
            "若攻击被连锁，则对方不能再使用用于连锁的那个技能，2轮": XiaoyueChainPunishmentTrait,
        },
    ))
