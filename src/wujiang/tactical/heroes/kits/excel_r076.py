"""R076 exact source-fragment assembly."""

from wujiang.tactical.heroes.biku import BikuAIPolicy, BikuLeftRightSkill, BikuSourceLinkTrait
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r076",
        skill_fragments={
            "神的左手，魔的右手（一回合一次；发动此技能时左边一定要有单位；召唤一个和左边单位能力值特性相同的单位在右边；此技能召唤的单位可以在召唤回合行动）": BikuLeftRightSkill,
        },
        traits={
            "此单位在场上有此单位的召唤物时无敌": BikuSourceLinkTrait,
        },
        ai_policy=BikuAIPolicy(),
    ))
