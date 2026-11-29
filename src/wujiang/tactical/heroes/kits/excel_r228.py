"""R228 exact source-row kit."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.original_cyber_dragon import OriginalCyberDragonRebalance


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r228",
        traits={
            "此单位可以在每个己方回合开始时随意分配自己能力值（最低为1）和形状，此单位的形状为1-6个任意摆放，不能斜着连接": OriginalCyberDragonRebalance,
        },
    ))
