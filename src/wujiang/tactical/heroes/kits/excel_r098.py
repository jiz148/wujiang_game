"""R098 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.qreener import (
    FlashAssaultSkill, QreenerAIPolicy, QreenerComboTrait, QreenerDamageEscapeTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r098",
        skill_fragments={
            "闪烁突袭(一回合2次，可在己方和敌方回合使用，瞬移到周围11*11范围内的单位周围，如果是敌方单位则对其造成两次普通攻击)": FlashAssaultSkill,
        },
        traits={
            "每次普通攻击后有1/3机率发动以下效果：此攻击次数+1，并且在下次攻击时攻+1，普攻半破魔": QreenerComboTrait,
            "每次收到伤害时有1/3机率使伤害无效并且移动两格": QreenerDamageEscapeTrait,
        },
        ai_policy=QreenerAIPolicy(),
    ))
