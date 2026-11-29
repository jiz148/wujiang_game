"""R112 exact source-row kit, hidden until its space mechanics are resolved."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.tenmon_r112 import SpaceFistSkill, TimeChaosSkill
from wujiang.tactical.heroes.tenmon_space import (
    TenmonSpaceEdgeSkill, TenmonSpaceLockTrait, TenmonSpaceManaTrait,
    TenmonSpaceMarkTrait, TenmonSpaceTwistSkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r112",
        skill_fragments={
            "裂空拳【1.5（3*3）": SpaceFistSkill,
            "￥时间混沌（范围全场；除此单位外速-3；4轮）": TimeChaosSkill,
            "空间末梢（一回合一次；瞬移到被此单位攻击或技能影响的空间中的一格）": TenmonSpaceEdgeSkill,
            "空间扭曲（一回合一次；直线移动被选择的空间5格，其中的单位也同时被移动，其中的单位若在移动路线上碰到其他单位则停止移动，并且与碰到的单位同时受到此单位攻的伤害）": TenmonSpaceTwistSkill,
        },
        traits={
            "此单位的攻击和技能针对单位和空间": TenmonSpaceMarkTrait,
            "被此单位攻击的空间下回合除此单位外不能进入或离开，4轮": TenmonSpaceLockTrait,
            "此单位在被此单位攻击和技能影响的空间中自然回魔": TenmonSpaceManaTrait,
        },
    ))
