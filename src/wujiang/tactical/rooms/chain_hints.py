"""Read-only hints for the responding seat. Never modify shared ReactionOption previews."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, Position, QueuedAction
from wujiang.tactical.skill_damage_catalog import skill_declares_damage


def _fixed_area(battle: Battle, action: QueuedAction) -> list[Position]:
    """A target ID or a skill's drawing geometry alone cannot promise an escape."""
    payload = action.payload
    if action.action_type == "attack" and action.effect_resolver is None:
        if payload.get("attack_cells"):
            # Separate attacks resolve just the current segment.
            return action.target_cells
        cell = battle.declared_target_position(payload)
        return [cell] if cell is not None else []
    if (action.action_type == "skill_effect" and action.effect_resolver is None
            and payload.get("effect_code") == "area_damage"):
        return battle.payload_positions(payload, "cells")
    if action.action_type == "skill" and not payload.get("target_cells_are_geometry_only"):
        if payload.get("declared_area_cells"):
            return battle.payload_positions(payload, "declared_area_cells")
        # Same direct-lock check as Battle.use_skill. An anchor can detonate
        # a wider area even when the clicked unit leaves the original cell.
        cell = battle.declared_target_position(payload)
        if cell is not None and payload.get("target_unit_id") and len(action.target_cells) <= 1:
            source = battle.units.get(action.actor_id)
            skill = source.skill_map().get(payload.get("skill_code")) if source else None
            if skill and skill.target_mode in {"ally", "enemy", "unit"} and not skill.target_unit_is_anchor:
                return [cell]
    return []


def add_response_hints(battle: Battle, state: dict[str, Any]) -> None:
    chain = state["pending_chain"]
    reactor_id = chain.get("current_unit_id")
    bundle = next((unit for unit in state["active_units"] if unit["unit_id"] == reactor_id), None)
    if bundle is None:
        return
    visible = {unit["id"]: unit for unit in state["units"]}
    action = battle.pending_chain.queued_action
    source = battle.units.get(action.actor_id)
    actor = battle.units.get(reactor_id)
    if source is None or source.unit_id not in visible or actor is None or actor.unit_id not in visible:
        return
    # The same public metadata drives the receiving seat's shield forecast.
    # Custom reactions without a declared shield grant cannot be inferred
    # from names like "wall", or from the fact that the reactor is an ally.
    shields = {(skill["code"], skill["name"]) for skill in visible[reactor_id].get("skills", [])
               if skill.get("temporary_shield_gain") or skill.get("shield_gain")}
    for option in bundle["reactions"]["actions"]:
        preview = option["preview"]
        if option["action_code"] == "evasion":
            area = _fixed_area(battle, action)
            if (not area or actor.unit_id not in action.reaction_target_unit_ids
                    or battle.effect_recipient(actor) is not actor
                    or not battle.unit_hit_count_for_cells(actor, area)):
                continue
            occupied = set(area)
            outside = [cell for cell in preview.get("cells", [])
                       if occupied.isdisjoint(battle.unit_cells_at(actor, Position(cell["x"], cell["y"])))]
            option["preview"] = {
                **preview,
                "evasion_area": [cell.to_dict() for cell in area],
                "outside_cells": outside,
                "resets_attack": bool(outside and action.action_type == "attack" and action.payload.get("attack_cells")
                                      and any(getattr(component, "resets_attack_on_full_evasion", False)
                                              for component in source.iter_components())),
            }
        elif (option["action_type"] == "skill" and (option["action_code"], option["action_name"]) in shields
              and action.action_type in {"attack", "skill"}):
            # Give the attack-vs-defense baseline only. Do not simulate other
            # reactions, run damage hooks, roll dice, or infer a guaranteed kill.
            payload = action.payload
            if action.action_type == "skill":
                skill = source.skill_map().get(payload.get("skill_code"))
                if not skill or not skill_declares_damage(skill):
                    continue
            estimates = {}
            for uid in preview.get("target_unit_ids", []):
                target = battle.units.get(uid)
                if (target is None or target is source or uid not in visible
                        or uid not in action.reaction_target_unit_ids
                        or any(component.ignores_incoming_piercing for component in target.iter_components())):
                    continue
                if action.action_type == "skill":
                    # A damaging skill can have its own formula or additional hits.
                    # Only surface explicitly declared risk, never an attack estimate.
                    if payload.get("ignore_shield") or uid in payload.get("piercing_target_unit_ids", ()):
                        estimates[uid] = {"pierce": "full"}
                    elif payload.get("half_ignore_shield"):
                        estimates[uid] = {"pierce": "half"}
                    continue
                full, half = battle.attack_shield_flags(source, target, payload=payload)
                if not (full or half):
                    continue
                power = battle.basic_attack_preview_power(source, payload)
                if not payload.get("single_hit_per_recipient") and payload.get("attack_cells"):
                    power += max(0, battle.unit_hit_count_for_cells(target, action.target_cells) - 1)
                if not full:
                    power = max(0, power - 1)
                defense = target.stat("defense")
                estimates[uid] = {
                    "pierce": "full" if full else "half", "power": power, "defense": defense,
                    "damage": round(battle.damage_rule.calculate_damage(power, defense), 4),
                }
            if estimates:
                option["preview"] = {**preview, "shield_break": estimates}
