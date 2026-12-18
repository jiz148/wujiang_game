"""R236 confirmed 2×2 body and mounted/unmounted ancient magnitude."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, Position, QueuedAction, Skill, Unit
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _anchor(battle: Battle, actor: Unit, payload: dict[str, Any] | None = None) -> Unit | None:
    data = payload or {}
    if "r236_magnitude_anchor_id" in data:
        anchor = battle.units.get(str(data["r236_magnitude_anchor_id"]))
        return anchor if _present(anchor) else None
    mount = battle.units.get(actor.mounted_on_unit_id or "")
    return mount if _present(mount) and mount.is_summon else actor


def _ring(battle: Battle, anchor: Unit | None) -> list[Position]:
    if not _present(anchor):
        return []
    body = set(battle.unit_cells(anchor))
    return sorted({cell for origin in body for cell in battle.neighbors(origin)
                   if cell not in body}, key=lambda cell: (cell.y, cell.x))


def _resolve_ancient_magnitude(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("r236_magnitude_target_id") or ""))
    anchor = _anchor(battle, actor, queued.payload)
    if (not _present(actor) or not _present(anchor) or not _present(target)
            or target is actor or target is anchor
            or not set(battle.unit_cells(target)).intersection(_ring(battle, anchor))):
        return
    rolled = queued.payload.get("r236_magnitude_die", 0)
    changes = None
    if rolled is None and direct_scoring():
        # The follow-up is still pending its public die. Apply the damage table
        # to each possible power after shield and other power modifiers.
        power = 3.5
        changes = tuple((face - power, 1 / 6) for face in range(1, 7))
    else:
        power = int(rolled or 0)
        if power < 1 or power > 6:
            return
        battle.log_public_event(f"{actor.name} 的远古震级以骰点{power}影响 {target.name}。",
                                source=actor, target=target)
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=power, is_skill=True,
        half_ignore_shield=True, action_name="远古震级",
        forecast_attack_changes=changes,
        tags={"skill", "ancient_magnitude", "earth"},
    ))


class AncientMagnitudeSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__(
            "ancient_magnitude", "远古震级",
            "大招：本场一次，公开掷1d6，以骰点为伤值半破魔伤害本体或当前坐骑身体外邻一周双方单位。",
            max_uses_per_battle=1, target_mode="self",
        )

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return _ring(battle, _anchor(battle, actor, payload))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        ids = payload.get("r236_magnitude_target_ids")
        if isinstance(ids, list):
            return [unit for unit_id in ids if _present(unit := battle.units.get(str(unit_id)))]
        anchor = _anchor(battle, actor, payload)
        return [unit for unit in battle.effect_units_at_cells(_ring(battle, anchor))
                if unit is not actor and unit is not anchor]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        anchor = _anchor(battle, actor, payload)
        return {"r236_magnitude_anchor_id": anchor.unit_id if anchor else "",
                "r236_magnitude_target_ids": [unit.unit_id for unit in
                                              self.get_target_units_for_payload(battle, actor, payload)]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.get_target_cells_for_payload(battle, actor, {})
        targets = [unit for unit in self.get_target_units_for_payload(battle, actor, {})
                   if unit.player_id == actor.player_id
                   or battle.unit_can_be_selected(unit, actor=actor)[0]]
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        score = -25.0  # reserve a one-use ultimate for a material opportunity
        enemy_impact = 0.0
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target.magic_immunity:
                continue
            shield = target.total_shields() > 0
            expected = sum(min(target.current_hp, battle.damage_rule.calculate_damage(
                max(0, face - (1 if shield else 0)), target.stat("defense")))
                for face in range(1, 7)) / 6.0
            impact = expected * 100.0 + (12.0 if shield else 0.0)
            if target.player_id != actor.player_id:
                if battle.unit_can_be_selected(target, actor=actor)[0]:
                    enemy_impact += impact
                    score += impact
            else:
                score -= impact * 1.5
        return score if enemy_impact > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        anchor = _anchor(battle, actor, payload)
        if not _present(anchor):
            return
        rolled = None
        if not direct_scoring():
            rolled = battle.roll_die(6, action_name="远古震级六面骰",
                                     beneficiary_player_id=actor.player_id)
            battle.log_public_event(f"{actor.name} 的远古震级公开掷出 {rolled} 点。", source=actor)
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target is actor or target is anchor:
                continue
            battle.queue_skill_effect_action(
                actor=actor, display_name="远古震级", effect_code="ancient_magnitude",
                payload={"r236_magnitude_target_id": target.unit_id,
                         "r236_magnitude_anchor_id": anchor.unit_id,
                         "r236_magnitude_die": rolled},
                target_units=[target], include_cell_units=False,
                hostile=target.player_id != actor.player_id,
                effect_resolver=_resolve_ancient_magnitude,
            )
