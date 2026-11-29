"""R152 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mind_demon import (
    HyperPerceptionSkill, MentalBurstSkill, MentalDriveSkill,
    MindSuppressSkill, NineManaLimitTrait,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r152",
        skill_fragments={
            "压制【1-9（身前1*1-9*9；没有伤害；被击中单位不能行动；直到被击中单位的下一个进攻回合结束；破魔；不能被回避；无视魔免）": MindSuppressSkill,
            "精神爆裂（2轮一次；给予全场被“压制”单位4的伤害）": MentalBurstSkill,
            "精神脑魔（2轮一次；可对自己使用；破魔；被击中单位向此单位宣言的方向尽量直线移动3格）": MentalDriveSkill,
            "￥超感知（3轮；“压制”变为随时使用）": HyperPerceptionSkill,
        },
        traits={"魔上限9": NineManaLimitTrait},
    ))
