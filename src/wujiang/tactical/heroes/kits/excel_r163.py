"""Exact R163 法玛尔 source assembly."""

from wujiang.tactical.heroes.f_warrior import FLargeManaDrainSkill
from wujiang.tactical.heroes.famal import FamalAntlerSkill, FamalGiantSkill, FamalRebalanceTrait
from wujiang.tactical.heroes.hero_kit import FragmentMappedHeroKit, register_hero_kit
from wujiang.tactical.heroes.mechanics.n import UnlimitedManaTrait


def install(r) -> None:
    register_hero_kit(FragmentMappedHeroKit(
        "excel_r163",
        skills={"吸魔": FLargeManaDrainSkill, "鹿角": FamalAntlerSkill, "巨大化": FamalGiantSkill},
        skill_fragments={"加魔": r.AddManaSkill},
        traits={"魔无上限": UnlimitedManaTrait,
                "攻守范在进攻回合开始时数值随意转化，上限7": FamalRebalanceTrait},
    ))
