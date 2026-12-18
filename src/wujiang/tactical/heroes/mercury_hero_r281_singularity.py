"""R281's same-name explosion, consolidation, and fresh Mercury body."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict


def _same_name(battle: Battle, actor: Unit) -> list[Unit]:
    return [unit for unit in battle.all_units()
            if unit.alive and not unit.banished and unit.position is not None
            and unit.name == actor.name]


def _ring(battle: Battle, unit: Unit) -> list[Position]:
    body = set(battle.unit_cells(unit))
    return sorted((cell for origin in body for dx in (-1, 0, 1)
                   for dy in (-1, 0, 1)
                   if (dx or dy) and battle.in_bounds(cell := origin.offset(dx, dy))
                   and cell not in body), key=lambda cell: (cell.y, cell.x))


def _blast(battle: Battle, source: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("mercury_blast_target_id") or ""))
    origin_id = str(queued.payload.get("mercury_blast_origin_id") or "")
    origin = (battle.units.get(origin_id)
              or next((unit for unit in battle.destroyed_units
                       if unit.unit_id == origin_id), None))
    if target is None or origin is None or not target.alive or target.position is None:
        return
    # A relocated recipient can escape the original body-ring before its effect.
    declared = {Position(int(pair[0]), int(pair[1]))
                for pair in queued.payload.get("mercury_blast_cells") or []}
    if not set(battle.unit_cells(target)).intersection(declared):
        return
    battle.resolve_damage(DamageContext(
        source=origin, target=target, attack_power=4,
        is_skill=True, action_name="奇点理论·同名爆发",
        tags={"skill", "mercury_singularity"},
    ))


def _consolidate(battle: Battle, source: Unit, queued: QueuedAction) -> None:
    from wujiang.tactical.heroes.registry import create_hero

    old_ids = [str(item) for item in queued.payload.get("mercury_old_ids") or []]
    old_bodies = [battle.units.get(unit_id) for unit_id in old_ids]
    old_bodies = [unit for unit in old_bodies if unit is not None and unit.alive]
    if not old_bodies:
        return
    newborn = create_hero("excel_r281", source.player_id)
    candidate_cells = {origin.offset(dx, dy)
                       for pair in queued.payload.get("mercury_old_positions") or []
                       for origin in [Position(int(pair[0]), int(pair[1]))]
                       for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                       if dx or dy}
    landings = sorted((cell for cell in candidate_cells
                       if battle.in_bounds(cell)
                       and battle.can_place_unit(newborn, cell, mover=newborn)),
                      key=lambda cell: (cell.y, cell.x))
    if not landings:
        battle.log_public_event("奇点理论结算时旧同名体周围没有合法落格，无法重构。",
                                source=source)
        return
    options = [f"{cell.x},{cell.y}" for cell in landings]
    choice = battle.optional_position_choice(
        source, options, action_name="奇点理论：选旧同名体周围的新体落格",
        kind="required_placement",
        choice_context={"source_unit_id": source.unit_id,
                        "mercury_singularity": source.unit_id},
    )
    if choice not in options:
        choice = options[0]
    x, y = (int(part) for part in choice.split(",", 1))
    landing = Position(x, y)
    if not battle.can_place_unit(newborn, landing, mover=newborn):
        return
    battle.summon_unit(newborn, landing)
    for unit in old_bodies:
        unit.suppress_mercury_split = True
    battle.replace_hero_turn_slots(old_ids, [newborn.unit_id])
    for unit in old_bodies:
        unit.current_hp = 0
        unit.alive = False
        battle.remove_unit(unit)
    battle.log_public_event(f"{source.name} 的奇点理论聚合出一名满状态新体，旧同名体全部破坏。",
                            source=newborn)


class MercurySingularitySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__(
            "mercury_singularity", "奇点理论",
            "同名体数量为大于1的奇数时可用；每个旧同名体对周围按攻4造成伤害，随后在旧同名体邻格选位召满状态新体并破坏全部旧体。",
            target_mode="self",
        )

    def possible_landings(self, battle: Battle, actor: Unit) -> list[Position]:
        from wujiang.tactical.heroes.registry import create_hero

        newborn = create_hero("excel_r281", actor.player_id)
        cells = {cell for old in _same_name(battle, actor)
                 for cell in _ring(battle, old)}
        return sorted((cell for cell in cells if battle.can_place_unit(
            newborn, cell, mover=newborn)), key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        count = len(_same_name(battle, actor))
        if count <= 1 or count % 2 == 0:
            return False, "场上同名体数量必须是大于1的奇数。"
        if not self.possible_landings(battle, actor):
            return False, "旧同名体周围没有可重构的合法落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        names = _same_name(battle, actor)
        cells = {cell for old in names for cell in _ring(battle, old)}
        return {"cells": positions_to_dict(sorted(cells,
                key=lambda cell: (cell.y, cell.x))),
                "target_unit_ids": [unit.unit_id for unit in names],
                "secondary_cells": positions_to_dict(self.possible_landings(battle, actor)),
                "requires_target": False, "choice_after_cast": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        old = _same_name(battle, actor)
        if len(old) <= 1 or len(old) % 2 == 0:
            return -1000.0
        score = 15.0 - 20.0 * len(old)
        for source in old:
            for target in battle.effect_units_at_cells(_ring(battle, source)):
                if target.magic_immunity:
                    continue
                if (target.player_id == source.player_id
                        and target.hero_code == "excel_r281"):
                    continue  # Every same-side Mercury has its printed friendly-damage immunity.
                damage = min(target.current_hp, battle.damage_rule.calculate_damage(4, target.stat("defense")))
                score += (damage * 80.0 if target.player_id != actor.player_id
                          else -damage * 120.0)
        score += 12.0 * max(0.0, 4.0 - actor.base_stats.attack)
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("kind") != "required_placement"
                or (prompt.get("choice_context") or {}).get("mercury_singularity") != actor.unit_id):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except ValueError:
            return -1000.0
        cell = Position(x, y)
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        return 10.0 - min((battle.unit_distance_to_cell(unit, cell)
                           for unit in enemies), default=0)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        old = list(_same_name(battle, actor))
        old_positions = [[unit.position.x, unit.position.y] for unit in old]
        total = sum(len(battle.effect_units_at_cells(_ring(battle, source)))
                    for source in old)
        index = 0
        for source in old:
            ring = _ring(battle, source)
            for target in list(battle.effect_units_at_cells(ring)):
                index += 1
                battle.queue_skill_effect_action(
                    actor=source, display_name="奇点理论·同名爆发",
                    effect_code="mercury_singularity_blast",
                    payload={"mercury_blast_target_id": target.unit_id, "attack_power": 4,
                             "mercury_blast_origin_id": source.unit_id,
                             "mercury_blast_cells": [[cell.x, cell.y]
                                                     for cell in ring],
                             "after_death_effect": True},
                    target_units=[target], include_cell_units=False,
                    hostile=target.player_id != source.player_id,
                    effect_resolver=_blast, segment_index=index,
                    segment_count=total,
                )
        battle.queue_skill_effect_action(
            actor=actor, display_name="奇点理论·聚合",
            effect_code="mercury_singularity_consolidate",
            payload={"mercury_old_ids": [unit.unit_id for unit in old],
                     "mercury_old_positions": old_positions,
                     "after_death_effect": True},
            target_units=[], include_cell_units=False, hostile=False,
            effect_resolver=_consolidate, suppress_logs=True,
        )
