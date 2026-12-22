"""Acting unit copies with a common mana pool and fresh kit instances."""

from __future__ import annotations

from wujiang.tactical.engine.core import Skill, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero


class SharedManaCopy(AbstractHero):
    """Use the original's mana even when a copy creates another generation."""

    is_unit_copy = True
    sync_health_with_source = True

    def __init__(self, player_id: int, source: Unit, root: Unit | None = None) -> None:
        if root is None:
            root = source.mana_source() if isinstance(source, SharedManaCopy) else source
        root = root or source
        self._shared_mana_source_id = getattr(root, "_shared_mana_source_id", root.unit_id)
        self.hero_name, self.hero_title = source.name, source.title
        self.role, self.attribute, self.race, self.level = (
            source.role, source.attribute, source.race, source.level)
        self.base_stats, self.max_health = source.base_stats, source.max_health
        self.base_footprint_offsets = list(source.base_footprint_offsets)
        self.footprint_offsets = list(source.footprint_offsets)
        self.raw_skill_text, self.raw_trait_text = source.raw_skill_text, source.raw_trait_text
        self._copied_skills = self.copy_skills(root)
        self._copied_traits = root.build_traits()
        super().__init__(player_id, is_summon=True)
        self.current_hp = source.current_hp
        self.current_mana, self.mana_points = root.current_mana, root.mana_points
        self.allow_unbounded_mana = root.allow_unbounded_mana

    def copy_skills(self, root: Unit) -> list[Skill]:
        return root.build_skills()

    def build_skills(self) -> list[Skill]:
        return self._copied_skills

    def build_traits(self) -> list[Trait]:
        return self._copied_traits

    def mana_source(self) -> Unit | None:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        return battle.units.get(self._shared_mana_source_id) if battle is not None else None

    @property
    def current_mana(self) -> float:
        root = self.mana_source()
        return root.current_mana if root is not None else self._own_mana

    @current_mana.setter
    def current_mana(self, value: float) -> None:
        root = self.mana_source()
        if root is None:
            self._own_mana = value
        else:
            root.current_mana = value
