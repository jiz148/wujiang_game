from __future__ import annotations

from abc import ABC
from typing import Optional

from wujiang.platform.id_sequence import IdSequence

from wujiang.tactical.engine.core import HeroUnit, Stats, Trait
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.trait_sources import printed_traits, trait_original


_unit_counter = IdSequence(1)


def build_unit_id(prefix: str) -> str:
    return f"{prefix}-{next(_unit_counter)}"


class AbstractHero(HeroUnit, ABC):
    ai_policy: HeroAIPolicy | None = None
    hero_code = "hero"
    hero_name = "武将"
    hero_title = ""
    role = ""
    attribute = ""
    race = ""
    level = 1
    base_stats = Stats(attack=1, defense=1, speed=1, attack_range=1, mana=0)
    raw_skill_text = ""
    raw_trait_text = ""
    max_health = 1.0

    def original_trait_text(self, trait: Trait) -> str:
        return trait_original(self.hero_code, self.raw_trait_text, trait.name, trait.source_fragment)

    def __init__(
        self,
        player_id: int,
        *,
        unit_id: Optional[str] = None,
        is_summon: bool = False,
        is_clone: bool = False,
    ) -> None:
        super().__init__(
            unit_id=unit_id or build_unit_id(self.hero_code),
            player_id=player_id,
            name=self.hero_name,
            title=self.hero_title or self.hero_name,
            role=self.role,
            attribute=self.attribute,
            race=self.race,
            level=self.level,
            base_stats=self.base_stats,
            raw_skill_text=self.raw_skill_text,
            raw_trait_text=self.raw_trait_text,
            max_health=self.max_health,
            is_summon=is_summon,
            is_clone=is_clone,
        )
        if self.raw_trait_text and self.raw_trait_text != "无":
            self._printed_traits = printed_traits(
                self.hero_code, self.raw_trait_text, tuple((t.name, t.source_fragment) for t in self.traits))
