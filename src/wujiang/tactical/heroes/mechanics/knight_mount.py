"""Ownership, opening placement and destruction timing for a knight's mount."""

from __future__ import annotations

from wujiang.tactical.engine.core import Battle, StatusEffect, Unit
from wujiang.tactical.heroes.mechanics.status_replacement import replace_status_by_name


def owned_mount(battle: Battle, rider: Unit, mount_code: str) -> Unit | None:
    # Dismounting, banishment and a change of controller never free the slot.
    return next((unit for unit in battle.all_units()
                 if unit.alive and unit.hero_code == mount_code
                 and rider.unit_id in (unit.mount_owner_id, unit.summoner_id)), None)


def start_mounted(battle: Battle, rider: Unit, mount: Unit) -> None:
    """Deploy an opening companion without casting the rider's summon skill."""
    if (not battle.unit_has_board_presence(rider) or rider.is_summon or rider.is_clone
            or owned_mount(battle, rider, mount.hero_code) is not None):
        return
    mount.is_mount = True
    mount.mount_owner_id = mount.summoner_id = rider.unit_id
    mount.can_act_on_entry_turn = True
    mount.turn_ready = True
    battle.add_unit(mount, rider.position)
    battle.set_mounted_state(rider, mount)


def mount_cooldown_turns(battle: Battle, rider: Unit) -> int:
    # A pending turn-end effect resolves after the rider's status tick.
    unfinished = (battle.unit_belongs_to_current_turn(rider)
                  and getattr(battle, "_resolving_turn_end_player_id", None) is None)
    return 2 if unfinished else 1


def start_mount_cooldown(battle: Battle, mount: Unit | None, status_name: str) -> None:
    if mount is None or mount.alive:
        return
    rider = battle.units.get(mount.mount_owner_id or mount.summoner_id)
    if rider is None or not rider.alive:
        return
    replace_status_by_name(battle, rider, StatusEffect(
        status_name, f"{mount.name}被破坏后，需隔一个完整的本人回合才能重召。",
        duration=mount_cooldown_turns(battle, rider), tick_scope="owner_turn_end"))
