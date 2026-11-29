"""R175 exact source fragments and their owning battle objects."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hope_emperor_r175 import (
    HopeFlashSkill, HopeLightningEmperorSkill, HopeStrangeShieldSkill,
    HopeUltimateSkill, HopeVictorySwordSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r175",
        skill_fragments={
            "必胜之剑（一回合一次；魔力点＋1，魔+1，对周围造成伤害）": HopeVictorySwordSkill,
            "奇异盾（被动技能；魔力点－1，包括此单位的周围5*5范围放一次墙）": HopeStrangeShieldSkill,
            "究级霍普（仅可使用一次；魔力点－10，名字改为“希望皇。究极霍普”，攻守速+2，魔免，自然回魔，攻击吸血，攻击一周）": HopeUltimateSkill,
            "霍普闪光（仅可在名字为“希望皇。究极霍普”时才能使用；魔力点-2；此回合攻击次数+1，移动次数+1，并且在此单位上放置一个“电光计数点”）": HopeFlashSkill,
            "电光皇。霍普（仅可使用一次；拿掉5个“电光计数点”使用；名字改为“电光皇。霍普”，每回合移动次数为速的数值，可穿人，穿人给予此单位攻的吸血伤害）": HopeLightningEmperorSkill,
        },
    ))
