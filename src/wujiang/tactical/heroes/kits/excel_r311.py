"""Exact source-row assembly for R311 圣剑锻造者。纹章."""

from wujiang.tactical.heroes.hero_kit import HeroKit, register_hero_kit
from wujiang.tactical.heroes.sword_forger import OneUltimatePerTurn, SwordSummonSkill


class SwordForgerKit(HeroKit):
    code = "excel_r311"

    def special_skill(self, fragment):
        source = str(fragment.get("fragment") or "")
        if source.startswith("￥圣剑。阿瓦隆（"):
            return SwordSummonSkill("avalon")
        if source.startswith("￥圣剑。伽勒班（"):
            return SwordSummonSkill("gallban")
        if source.startswith("￥神剑。不死鸟（"):
            return SwordSummonSkill("phoenix")
        return None

    def special_trait(self, fragment):
        return OneUltimatePerTurn() if fragment.get("fragment") == "一回合最多使用一次大招" else None


def install(r) -> None:
    register_hero_kit(SwordForgerKit())
