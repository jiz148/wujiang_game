"""R276 hidden kit while the forced-skill and movement timing are completed."""

from wujiang.tactical.heroes.goblin_r276 import (
    GoblinBeggingSkill, GoblinDismissSkill, GoblinGreedSkill,
    GoblinUnstoppableSkillsTrait,
)
from wujiang.tactical.heroes.goblin_trick_r276 import GoblinTrickSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.source_flyover import source_named_flyover


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r276",
        skills={"飞越": source_named_flyover},
        skill_fragments={
            "敷衍了事（2轮一次；范3；随时使用；可以在对方使用技能的瞬间发动；对方魔+2；一次技能无效化）": GoblinDismissSkill,
            "求饶（2轮一次；随时使用；对方攻击或技能时可以瞬间使用；对方攻击或技能无效，视为没用使用，并且增加一次移动机会；下回合结束前无法对此单位攻击或技能和造成伤害）": GoblinBeggingSkill,
            "无谋的贪心（2轮一次；本回合此单位移动机会增加2次；之后两个己方回合不能移动）": GoblinGreedSkill,
            "哄骗（3轮一次；破魔；被击中的单位尽量使用一个技能；被击中方可以选择使用方向）": GoblinTrickSkill,
        },
        traits={"此单位所有技能无视魔免": GoblinUnstoppableSkillsTrait},
    ))
