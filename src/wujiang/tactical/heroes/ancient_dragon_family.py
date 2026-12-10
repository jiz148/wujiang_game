"""Shared rules for the three ancient-dragon brothers."""

from __future__ import annotations

from wujiang.tactical.engine.core import Battle, HeroUnit, Position, Trait, Unit
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


class StationaryDragonDiscount(Trait):
    def __init__(self, name: str, description: str) -> None:
        super().__init__(name, description)
        self.free_used_turn = -1

    def free_available(self, battle: Battle, actor: Unit) -> bool:
        return actor is self.owner and not actor.moved_this_turn and self.free_used_turn != battle.turn_number

    def consume_free_use(self, battle: Battle) -> None:
        self.free_used_turn = battle.turn_number

    def can_use_normal_move(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        if actor is self.owner and self.free_used_turn == battle.turn_number:
            return False, f"{self.name}：使用原地免费资格后，本轮不能普通移动。"
        return True, ""


def ancient_dragon_origin(battle: Battle, unit: Unit) -> bool:
    """A real ancient-dragon hero or a summon directly created by one."""
    if isinstance(unit, HeroUnit) and not unit.is_summon and not unit.is_clone:
        return unit.race == "古龙"
    if not unit.is_summon or not unit.summoner_id:
        return False
    source = battle.units.get(unit.summoner_id)
    if source is None:
        source = next((old for old in battle.destroyed_units
                       if old.unit_id == unit.summoner_id), None)
    return bool(source is not None and isinstance(source, HeroUnit)
                and not source.is_summon and not source.is_clone and source.race == "古龙")


def ancient_dragon_targets(battle: Battle, actor: Unit, *, cells: list[Position] | None = None,
                           include_caster: bool = False, declared_ids: list[str] | None = None) -> list[Unit]:
    area = set(cells if cells is not None else square_around_cells(battle, battle.unit_cells(actor), 2))
    original = set(declared_ids) if declared_ids is not None else None
    return [unit for unit in battle.all_units()
            if unit.alive and not unit.banished and unit.position is not None
            and (original is None or unit.unit_id in original)
            and ((include_caster and unit is actor) or ancient_dragon_origin(battle, unit))
            and any(cell in area for cell in battle.unit_cells(unit))]
