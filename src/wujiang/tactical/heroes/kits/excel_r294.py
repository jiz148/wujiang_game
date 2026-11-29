"""Exact source-row assembly for 米帕."""

from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mipa import (
    MipaCloneSkill, MipaLinkedDefense, MipaProtectSkill, MipaRecoverySkill,
)


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r294",
        skills={"米帕？": MipaProtectSkill, "米帕~": MipaRecoverySkill, "米帕！": MipaCloneSkill},
        traits={"每次承受伤害时可以把位置相连接的同名单位的守加起来当作此单位的守计算": MipaLinkedDefense},
    ))
