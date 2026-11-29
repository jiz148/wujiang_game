"""R267 source-exact kit: ring bursts, sword, bone field, and death return."""

from wujiang.tactical.heroes.evil_skeleton_completion import (
    SkeletonBonePunchSkill, SkeletonDeathReturnTrait, SkeletonEvilSwordSkill,
    SkeletonExtraFlyoverTrait,
)
from wujiang.tactical.heroes.evil_skeleton_r267 import (
    SkeletonExplosionSkill, SkeletonIsolationTrait, SkeletonSoulExplosionSkill,
)
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.source_flyover import source_named_flyover


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r267",
        skills={"飞越": source_named_flyover},
        skill_fragments={
            "爆裂（一回合可以使用一次；伤4；打一周）": SkeletonExplosionSkill,
            "魂爆（血-1/2发动，伤4，打一周，针对此技能使用被动技能的单位当回合不可以再使用技能）": SkeletonSoulExplosionSkill,
            "邪恶短剑（一回合一次；造成一次伤害；带有以下破魔效果：被击中单位直到下回合结束前魔以外的最高的能力-1，此单位攻或守+1）": SkeletonEvilSwordSkill,
            "¥白骨拳。冥界巴士（对5*5区域使用，范3，将该区域尽可能召唤并填满“白骨”：攻1守5速2范1；无法召唤在有分身或隐身单位的区域上；对有分身以外的单位造成伤害）": SkeletonBonePunchSkill,
        },
        traits={
            "此单位周围5*5内没有非己方单位时速+1，隐身并且自然回血，自然回魔": SkeletonIsolationTrait,
            "每回合可以不费魔额外使用一次“飞跃”": SkeletonExtraFlyoverTrait,
            "此单位被破坏后在原地召唤一个“白骨”并且在周3*3内划定区域，如果在之后第3个己方回合那片范围内存在此单位召唤的“白骨”，则破坏那个“白骨”，并满状态召唤此单位": SkeletonDeathReturnTrait,
        },
    ))
