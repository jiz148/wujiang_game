"""R289 exact source-row kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.meteor_swordsman_r289 import (
    MeteorArcAttackTrait, MeteorContractSkill, MeteorEqualPainSkill,
    MeteorPainResetTrait, MeteorRefreshSkill, MeteorSwallowSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r289",
        skill_fragments={
            "剑术。契约（2轮一次；击中后，单位和被击中单位的当前血量同时乘以此单位声明的百分比）": MeteorContractSkill,
            "秘剑。燕反【1（伤2；可以每回合舍弃一次攻击机会不费魔使用一次；此技能被视为普通攻击；破魔；无法被回避）": MeteorSwallowSkill,
            "¥剑术。刷新（将此单位血，魔回复满，并且除此技能外的大招重置）": MeteorRefreshSkill,
            "¥剑术。痛分（随时使用；破魔；将此单位的血量和被击中单位的血量变为两个数值的总和／2）": MeteorEqualPainSkill,
        },
        traits={"弧形攻击": MeteorArcAttackTrait,
                "每次此单位血量有变化时“剑术，同分”重置，在当回和不能使用": MeteorPainResetTrait},
    ))
