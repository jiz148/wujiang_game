"""Exact source-row assembly for R122 仪式巫女."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.ritual_miko import (
    RitualAirflow, RitualBarrier, RitualDirectionRecord, RitualDragons,
    RitualEight, RitualShikigami, RitualWorld,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r122",
        skill_fragments={
            "【2固有结界（每个己方回合开始时才能发动；本回合内速+2，并且可以随时移动）": RitualBarrier,
            "仪式。式神（“→↙↙→↑” 攻4守6速4范3；占4格；每次攻击都1/2几率重置本回合攻击数和移动数）": RitualShikigami,
            "仪式。气流（↑↓←→”横竖5格；伤4；带有以下破魔效果：攻-1，速-1，到1，不可叠加，3轮）": RitualAirflow,
            "仪式。八方（“→↗↑↖←↙↓↘”6*6；伤5；半破魔）": RitualEight,
            "仪式。双蛟（“↘←↑→↓”2*10；伤5，带有以下破魔效果：守-1，不能使用主动技能，不可叠加，3轮）": RitualDragons,
            "仪式。世界（“↓↖↗↘↙↑↑↓←→”直接随机破坏场上N个单位，不能被连锁，无视魔免，无视无敌，N=场上除此单位外的单位数/2，向上取整)": RitualWorld,
        },
        traits={
            "此单位每次移动都会根据移动方向记录都会以一下符号”↑↓←→↖↗↘↙“记录在“记录”中": RitualDirectionRecord,
        },
    ))
