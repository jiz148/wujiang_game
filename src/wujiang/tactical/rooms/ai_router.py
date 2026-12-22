"""Live battle AI selection.

Rooms bind the mode captured at creation for each call, including in background jobs.
Direct callers without a room continue to use the operator configuration.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional
from contextlib import contextmanager
from contextvars import ContextVar

from wujiang.platform.app_settings import ai_decision_mode
from wujiang.tactical.engine.core import Battle, Position, Unit
from wujiang.tactical.heroes.ai_policy import action_success_probability
from wujiang.tactical.rooms import ai as detailed
from wujiang.tactical.rooms import model_ai
from wujiang.tactical.rooms import simple_ai
from wujiang.tactical.rooms import tendency

_detailed_picker = ContextVar("ai_isolated_detailed_picker", default=False)
_room_mode = ContextVar("room_ai_mode", default=None)


@contextmanager
def detailed_picker_scope():
    token = _detailed_picker.set(True)
    try:
        yield
    finally:
        _detailed_picker.reset(token)


def choose_for_room(room, chooser, *args):
    """Preserve the direct chooser signatures used by AI capture and playback.

    Bind in the executing thread. Parallel pre-turn probes use a partial
    GameRoom with no settings and force detailed_picker_scope separately.
    """
    settings = getattr(room, "room_settings", None)
    token = _room_mode.set(settings.ai_mode if settings else None)
    try:
        return chooser(room.battle, *args)
    finally:
        _room_mode.reset(token)


def _picker(mode: str | None = None):
    if _detailed_picker.get():
        return detailed
    if mode is None:
        mode = _room_mode.get() or ai_decision_mode()
    if mode == "model":
        return model_ai
    if mode == "tendency":
        return tendency
    if mode == "simple":
        return simple_ai
    return detailed


def choose_turn_bundle_action(
    battle: Battle,
    units: Iterable[Unit],
    difficulty: str,
) -> tuple[dict[str, Any], Optional[Unit]]:
    picker = _picker()
    units = tuple(units)
    if picker is detailed:
        from wujiang.tactical.rooms.ai_parallel import take_turn_result
        prepared = take_turn_result(battle, list(units), difficulty)
        if prepared is not None:
            return prepared
        return picker.choose_turn_bundle_action(battle, units, difficulty)
    # Keep forced attacks below even if every discretionary action would fail.
    eligible = tuple(unit for unit in units if action_success_probability(unit) > 0)
    action, actor = (picker.choose_turn_bundle_action(battle, eligible, difficulty)
                     if eligible else ({"type": "end_turn"}, None))
    if action.get("type") in {"end_turn", "pass_unit"}:
        passing_units = (actor,) if action["type"] == "pass_unit" and actor is not None else units
        required, obligated = battle.required_turn_attack(passing_units)
        if required is not None:
            return required, obligated
    elif action.get("type") == "attack" and actor is not None:
        required, obligated = battle.required_turn_attack((actor,), preferred=action)
        if required is not None:
            return required, obligated
    return action, actor


def choose_instant_action(
    battle: Battle,
    units: Iterable[Unit],
    difficulty: str,
) -> Optional[dict[str, Any]]:
    picker = _picker()
    if picker is not detailed:
        units = tuple(unit for unit in units if action_success_probability(unit) > 0)
    return picker.choose_instant_action(battle, units, difficulty)


def choose_chain_reaction(
    battle: Battle,
    reactor: Unit,
    options: list[dict[str, Any]],
    difficulty: str,
) -> Optional[dict[str, Any]]:
    if action_success_probability(reactor) <= 0:
        return None
    return _picker().choose_chain_reaction(battle, reactor, options, difficulty)


def choose_respawn_action(
    battle: Battle,
    unit: Unit,
    options: list[Position],
    difficulty: str,
) -> Optional[dict[str, Any]]:
    return _picker().choose_respawn_action(battle, unit, options, difficulty)


def choose_damage_choice_action(battle: Battle) -> dict[str, Any]:
    return _picker().choose_damage_choice_action(battle)
