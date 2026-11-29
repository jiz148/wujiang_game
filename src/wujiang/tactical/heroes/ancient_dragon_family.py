"""Shared target identity for the three ancient-dragon brothers."""

from __future__ import annotations

from wujiang.tactical.engine.core import Battle, HeroUnit, Unit
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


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


def ancient_dragon_targets(battle: Battle, actor: Unit) -> list[Unit]:
    area = set(square_around_cells(battle, battle.unit_cells(actor), 2))
    return [unit for unit in battle.all_units()
            if unit.alive and not unit.banished and unit.position is not None
            and ancient_dragon_origin(battle, unit)
            and any(cell in area for cell in battle.unit_cells(unit))]
