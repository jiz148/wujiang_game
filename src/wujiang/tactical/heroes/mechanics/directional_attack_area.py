"""Areas available to a repeated attack that preserves the actor's normal shape."""

from __future__ import annotations

from wujiang.tactical.engine.core import ActionError, Battle, Position, QueuedAction, Unit
from wujiang.tactical.heroes.common import positions_to_dict


def ordinary_attack_areas(battle: Battle, actor: Unit) -> list[list[Position]]:
    """Enumerate legal current basic attack areas without spending an attack action."""
    if actor.position is None or actor.cannot_attack:
        return []
    areas: dict[tuple[tuple[int, int], ...], list[Position]] = {}
    for target in battle.all_units():
        if target is actor or not target.alive or target.banished or target.position is None:
            continue
        if not battle.unit_can_be_selected(target, actor=actor)[0]:
            continue
        for cell in battle.unit_cells(target):
            attack = {"type": "attack", "unit_id": actor.unit_id,
                      "target_unit_id": target.unit_id, "x": cell.x, "y": cell.y,
                      "cells": [cell.to_dict()], "reaction_attack": True}
            if not battle.attack_target_allowed(actor, target, payload=attack)[0]:
                continue
            try:
                area = battle.basic_attack_area_cells_for_payload(actor, attack) or [cell]
            except (ActionError, ValueError, TypeError):
                continue
            key = tuple(sorted((item.x, item.y) for item in area))
            areas[key] = area
    return list(areas.values())


def _resolve_repeated_attack(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    if not actor.alive or actor.banished or actor.position is None or actor.cannot_attack:
        return
    cells = battle.payload_positions(queued.payload, "attack_cells")
    tags = {"attack", "area_attack", str(queued.payload["repeated_attack_code"])}
    single_cell_damage = not queued.payload.get("count_covered_cells", False)
    contexts = []
    for target in battle.effect_units_at_cells(cells, ignore=actor):
        ctx = battle.resolve_attack_damage(
            actor, target, action_name=queued.display_name, tags=tags,
            payload={"queued_resolution": True, "reaction_attack": True,
                     "attack_cost": 0, "attack_cells": positions_to_dict(cells),
                     "area_attack": True, "single_hit_per_recipient": single_cell_damage,
                     "target_unit_id": target.unit_id,
                     **({"attack_power_override": queued.payload["attack_power_override"]}
                        if "attack_power_override" in queued.payload else {})})
        if ctx is not None:
            contexts.append(ctx)
    actor.notify_basic_attack_finished(battle, queued.payload, contexts, missed=not contexts)


def queue_repeated_basic_attacks(battle: Battle, actor: Unit, *,
                                 cells: list[Position], count: int,
                                 name: str, code: str,
                                 attack_power: float | None = None,
                                 count_covered_cells: bool = False) -> None:
    """Queue each hit separately so the next one sees post-chain occupants."""
    for index in range(1, count + 1):
        payload = {"attack_cells": positions_to_dict(cells),
                   "origin_action_type": "attack", "attack_cost": 0,
                   "repeated_attack_code": code, "refresh_cell_targets": True}
        if attack_power is not None:
            payload["attack_power_override"] = attack_power
        if count_covered_cells:
            payload["count_covered_cells"] = True
        queued = battle.build_skill_effect_action(
            actor=actor, display_name=f"{name}第{index}击",
            effect_code=f"{code}_strike", effect_resolver=_resolve_repeated_attack,
            target_cells=cells, payload=payload,
            segment_index=index, segment_count=count)
        battle.queue_followup_action(queued)
