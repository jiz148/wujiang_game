"""R107 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.ranger import ArcaneStepSkill, ElectronicTrainSkill, RangerCloneAfterAttackTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r107",
        skill_fragments={
            "奥术【0.5（选择一个地方移动到那里）": ArcaneStepSkill,
            "电子列车（2轮一次；随时使用；移动8格）": ElectronicTrainSkill,
        },
        traits={
            "此单位分身可以攻击，不会因为被技能影响所破坏，攻击后被破坏": RangerCloneAfterAttackTrait,
        },
    ))
