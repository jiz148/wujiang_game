"""R084 exact source-row kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.yokai_descendant import (
    YokaiIntimidateSkill, YokaiLargeDrainSkill, YokaiPassiveSealSkill,
    YokaiUltimateResetTrait,
)
from wujiang.tactical.heroes.yokai_completion import (
    YokaiMoveSkill, YokaiNightParadeSkill, YokaiSharedUsageTrait,
    YokaiStabSkill, YokaiTransformSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r084",
        skill_fragments={
            "吸魔（大）": YokaiLargeDrainSkill,
            "秘术。移（3轮一次；选择一个单位，在这回合后第3个己方回合开始时移动到那个单位周围）": YokaiMoveSkill,
            "￥秘术。化（攻守速+1；3轮；并且复制一个自己，复制体在3轮后破坏；共用魔；共享回合技能数限制；此技能效果不能叠加，再次使用则先破坏上一个召唤的复制体）": YokaiTransformSkill,
            "秘术。刺（3轮一次；7格；任意转向；不能重叠）": YokaiStabSkill,
            "恐吓【1（对方下回合不能攻击或技能；一回合一次）": YokaiIntimidateSkill,
            "秘术。印（3轮一次；破魔；使对方此回合使用过的被动技能不能发动；3轮）": YokaiPassiveSealSkill,
            "妖术。百鬼夜行（3轮一次；投骰子，并且召唤骰子点数数量的“厉鬼”；召唤的“厉鬼”能力值始召唤终与此单位相同，魔为0，并且可以在召唤回合行动；此技能召唤的单位3轮后破坏）": YokaiNightParadeSkill,
        },
        traits={"每破坏一个对方武将，重置大招": YokaiUltimateResetTrait},
        extra_trait_factories=(YokaiSharedUsageTrait,),
    ))
