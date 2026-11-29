"""R234 exact source-fragment assembly."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.hot_samurai import SamuraiHeatTrait, SamuraiSkillPursuitTrait, UniqueBladeSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r234",
        skill_fragments={"¥奇绝刃（2*4）": UniqueBladeSkill},
        traits={
            "此单位周围7*7的单位在己方回合结束时受到4的伤害，每当这个效果对其他单位发动时重置“奇绝刀”": SamuraiHeatTrait,
            "当场上有对方单位使用主动技能后，此单位可以瞬移到该单位周围": SamuraiSkillPursuitTrait,
        },
    ))
