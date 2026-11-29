"""Exact source-fragment assembly for R054 魔导神官."""

from wujiang.tactical.heroes.grand_magus_astrasa import AstrasaMageWallSkill
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.magus_cleric import MagusBlinkSkill, MagusEmblemSkill, MagusTransferSkill


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r054",
        skill_fragments={
            "瞬移（2轮一次）": MagusBlinkSkill,
            "大魔法。传送（2轮一次；仅能对己方单位使用，使用时宣言一个位置；那个单位在下个己方回合开始时瞬移到那个位置）": MagusTransferSkill,
            "大魔法。纹章（一回合一次；5*5，己方回复（大））": MagusEmblemSkill,
            "魔法使之墙【1（一回合最多使用一次；被动技能；挡住一次攻击，技能；无视破魔）": AstrasaMageWallSkill,
        },
    ))
