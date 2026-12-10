"""R217 source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.gale_birdman_joe import (
    JoeAIPolicy, JoeFeatherFanSkill, JoeSkillStorageTrait, JoeTouchdownSkill,
)
from wujiang.tactical.heroes.mechanics.element_hunter import RendingSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r217",
        ai_policy=JoeAIPolicy(),
        skills={"羽毛扇": JoeFeatherFanSkill, "撕裂": RendingSkill,
                "达阵": JoeTouchdownSkill},
        traits={"被己方单位的主动技能击中后那个技能无效化并且储存在此单为上，最多储存一个技能":
                JoeSkillStorageTrait},
    ))
