"""Exact source-row kit for R169 神圣魔导王."""

from wujiang.tactical.heroes.grand_magus_astrasa import AstrasaMageWallSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.sacred_magus_king import (
    DimensionBurst, MagicAttraction, MagusBeastSkill, MagusIceWallPassTrait,
    SacredBlink, SummonIceWall,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r169",
        skill_fragments={
            "魔导兽【1.5（2轮不费魔一次；可以在召唤回合行动；攻4守4速4范2；攻击吸魔；吸的魔加到此单位的召唤者上；可以被名字中带有“魔导”的武将乘骑；在己方回合开始时只能选择一个此单为召唤的“魔导兽”留下）": MagusBeastSkill,
            "￥瞬移": SacredBlink,
            "魔力召引（一回合一次；魔+投色子的数量）": MagicAttraction,
            "召唤冰墙（一回合一次；伤害直线5格；只能横竖施放；之后在五个中没有单位的位置制造地形；最后可和此单位的乘骑单位一起瞬移到召唤的地形任意点上）": SummonIceWall,
            "次元魔爆【3（3*3；破魔）": DimensionBurst,
            "魔法使之墙【1（一回合最多使用一次；被动技能；挡住一次攻击，技能；无视破魔）": AstrasaMageWallSkill,
        },
        traits={
            "此单位和此单位的召唤物可以穿过或停留在此单位制造的地形": MagusIceWallPassTrait,
        },
    ))
