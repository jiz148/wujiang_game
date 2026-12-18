"""R182 六武冢。火门: planted blast points and two ways to detonate them."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, MoveContext,
    Position, QueuedAction, Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.clan_guard import (
    ClanGuardTraitBase, clan_neighbors, present,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS


class FiregateBlastPoint(BattleFieldEffect):
    """One visible point; multiple sources and points on one cell remain distinct."""

    def __init__(self, source_id: str, cell: Position, point_id: int) -> None:
        super().__init__("爆炸点", "可由六武冢的连锁爆破或集中爆破引爆。")
        self.source_id = source_id
        self.cell = cell
        self.point_id = point_id

    def affected_cells(self, battle: Battle) -> list[Position]:
        return [self.cell]

    def board_marker(self, battle: Battle) -> str:
        return "爆"


def blast_points(battle: Battle) -> list[FiregateBlastPoint]:
    return [field for field in battle.field_effects
            if isinstance(field, FiregateBlastPoint)]


def _observable_units(battle: Battle, actor: Unit, cells: list[Position]) -> list[Unit]:
    return [unit for unit in battle.effect_units_at_cells(cells)
            if unit.player_id == actor.player_id
            or battle.unit_can_be_selected(unit, actor=actor)[0]]


def _place_blast_points(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    latest_live_id = max((point.point_id for point in blast_points(battle)), default=0)
    next_id = max(latest_live_id, getattr(battle, '_firegate_last_point_id', 0)) + 1
    for cell in battle.payload_positions(queued.payload, "cells"):
        battle.add_field_effect(FiregateBlastPoint(actor.unit_id, cell, next_id), source=actor)
        battle._firegate_last_point_id = next_id
        next_id += 1


def _remove_blast_points(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    selected = set(queued.payload.get("point_ids") or [])
    for point in list(blast_points(battle)):
        if point.point_id in selected:
            battle.remove_field_effect(point)


def _resolve_firegate_damage(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    # Older queued blasts stored the skill value in raw_damage alongside zero power.
    power = queued.payload["raw_damage"] if "raw_damage" in queued.payload else queued.payload["attack_power"]
    with battle.defer_win_condition():
        targets = set(queued.target_unit_ids)
        for unit in battle.effect_units_at_cells(queued.target_cells):
            if unit.unit_id in targets:
                battle.resolve_damage(DamageContext(
                    source=actor, target=unit, attack_power=power,
                    is_skill=True, action_name=queued.display_name,
                    tags=set(queued.payload['tags']),
                    area_cell_hits=battle.unit_hit_count_for_cells(unit, queued.target_cells),
                ))
        if queued.payload.get('firegate_place_points'):
            _place_blast_points(battle, actor, queued)
        if 'firegate_segments' in queued.payload:
            next_index = queued.payload['segment_index']
            segments = queued.payload['firegate_segments']
            if next_index < len(segments):
                _queue_firegate_chain_segment(battle, actor, queued.display_name, segments, next_index,
                                              queued.payload['point_ids'])
                return
        if 'point_ids' in queued.payload:
            _remove_blast_points(battle, actor, queued)


def _queue_firegate_damage(battle: Battle, actor: Unit, display_name: str, code: str,
                           cells: list[Position], recipient_ids: list[str], attack_power: float,
                           *, details: dict[str, Any]) -> None:
    battle.queue_skill_effect_action(
        actor=actor, display_name=display_name, effect_code="area_damage",
        payload={"cells": positions_to_dict(cells), "attack_power": attack_power,
                 "tags": ["skill", code], "target_must_occupy_declared_cell": True, **details},
        target_cells=cells, target_units=[battle.units[unit_id] for unit_id in recipient_ids
                                         if unit_id in battle.units], include_cell_units=False,
        effect_resolver=_resolve_firegate_damage,
    )


def _queue_firegate_chain_segment(battle: Battle, actor: Unit, display_name: str,
                                  segments: list[tuple[dict[str, int], list[str]]], index: int,
                                  point_ids: list[int]) -> None:
    cell, targets = segments[index]
    _queue_firegate_damage(battle, actor, display_name, 'firegate_chain_blast',
                           [Position(cell['x'], cell['y'])], targets, 4,
                           details={'firegate_segments': segments, 'point_ids': point_ids,
                                    'segment_index': index + 1, 'segment_count': len(segments),
                                    'after_death_effect': index > 0})


class FiregateAreaSkill(Skill):

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def directly_damages_on_use(self) -> bool:
        return True

    def reaction_window_timing(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> str:
        # The committed damage segment supplies the actual reaction window.
        return "after"

    def declared_recipient_ids(self, battle: Battle, actor: Unit, cells: list[Position]) -> list[str]:
        recipients = battle.effect_units_at_cells(cells)
        declaration = battle.resolving_action
        if (declaration is not None and declaration.actor_id == actor.unit_id
                and declaration.payload.get('skill_code') == self.code):
            affected = set(declaration.target_unit_ids)
            recipients = [unit for unit in recipients if unit.unit_id in affected]
        return [unit.unit_id for unit in recipients]


class FiregateDamageSkill(FiregateAreaSkill):
    """An attack-power-4 area effect that leaves blast points."""

    def ai_attack_power(self, battle, actor, payload, target, cells) -> float:
        return 4.0 + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        raise NotImplementedError

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_firegate_cells")
        return declared or match_payload_pattern(payload, self.patterns(battle, actor))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_firegate_cells": positions_to_dict(
            match_payload_pattern(payload, self.patterns(battle, actor)))}

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有合法攻击区域。"
        if payload and ("cells" in payload or "declared_firegate_cells" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择合法的攻击区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        preview = pattern_selection_preview(patterns)
        preview.update(target_unit_ids=[unit.unit_id for unit in _observable_units(
            battle, actor,
            [cell for group in patterns for cell in group])], secondary_cells=[],
            requires_target=True)
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        return self.pattern_value(battle, actor, cells, {point.cell for point in blast_points(battle)})

    def pattern_value(self, battle: Battle, actor: Unit, cells: list[Position], points: set[Position]) -> float:
        value = sum(1.5 for cell in cells if cell not in points)
        for target in _observable_units(battle, actor, cells):
            if target.magic_immunity or target.total_shields() > 0:
                continue
            power = self.ai_attack_power(battle, actor, {}, target, cells)
            amount = battle.damage_rule.calculate_damage(power, target.stat("defense"))
            magnitude = min(target.damage_fraction_after_limits(amount), target.current_hp) * 100.0
            value += magnitude if target.player_id != actor.player_id else -magnitude * 1.5
        return value - (36.0 if self.mana_cost else 20.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        points = {point.cell for point in blast_points(battle)}
        ranked = sorted(self.patterns(battle, actor),
                        key=lambda cells: self.pattern_value(battle, actor, cells, points), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in ranked[:4]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def execute(self, battle: Battle, actor: Unit,
                payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        targets = self.declared_recipient_ids(battle, actor, cells)
        _queue_firegate_damage(battle, actor, self.name, self.code, cells, targets, 4,
                               details={'firegate_place_points': True})


class FiregateHeavyBomb(FiregateDamageSkill):
    def __init__(self) -> None:
        super().__init__("firegate_heavy_bomb", "重磅炸弹",
                         "费1.5魔；范内选4×4，按攻4结算伤害，并在区域每格放置爆炸点。",
                         mana_cost=1.5, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 4, 4)


class FiregatePassiveLock(StatusEffect):
    def __init__(self, skill_code: str) -> None:
        super().__init__("炸弹鞭封护", "本全局轮内不能再使用刚才保护炸弹鞭的同一被动技能。",
                         duration=1, tick_scope="any_turn_end")
        self.skill_code = skill_code

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill.code == self.skill_code:
            return True, "本轮已用该被动保护炸弹鞭。"
        return False, ""


class FiregateBombWhip(FiregateDamageSkill):
    def __init__(self) -> None:
        super().__init__("firegate_bomb_whip", "炸弹鞭",
                         "每本人轮一次；沿所选方向3格按攻4结算伤害并放点；保护此技的同一被动本轮不能再用。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        return [cells for dx, dy in ALL_DIRECTIONS
                if (cells := battle.line_positions(actor.position, (dx, dy), 3))]

    def on_action_chained(self, battle: Battle, declared_action: QueuedAction,
                          reaction: QueuedAction) -> None:
        if (declared_action.payload.get("origin_skill_code") != self.code
                or reaction.action_type != "reaction_skill"):
            return
        reactor = battle.units.get(reaction.actor_id)
        if reactor is None:
            return
        code = str(reaction.payload.get("action_code") or reaction.payload.get("skill_code") or "")
        used = reactor.skill_map().get(code)
        if not getattr(used, 'ai_reaction_shield', False):
            return
        reaction.payload['firegate_shields_before'] = {
            unit.unit_id: unit.total_shields() for unit_id in declared_action.target_unit_ids
            if (unit := battle.units.get(unit_id)) is not None
        }

    def on_chain_reaction_resolved(self, battle: Battle, declared_action: QueuedAction,
                                   reaction: QueuedAction) -> None:
        previous = reaction.payload.pop('firegate_shields_before', None)
        if not previous or not any(unit.total_shields() > amount for unit_id, amount in previous.items()
                                   if (unit := battle.units.get(unit_id)) is not None):
            return
        reactor = battle.units.get(reaction.actor_id)
        code = str(reaction.payload.get("action_code") or reaction.payload.get("skill_code") or "")
        if reactor is not None and not any(isinstance(status, FiregatePassiveLock) and status.skill_code == code
                                            for status in reactor.statuses):
            reactor.add_status(FiregatePassiveLock(code))


class FiregateDivineFire(FiregateDamageSkill):
    def __init__(self) -> None:
        super().__init__("firegate_divine_fire", "六武冢的神火",
                         "每本人轮一次；范内选2×6或6×2，按攻4结算伤害并在区域每格放点。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return list({tuple(cells): cells
                     for width, height in ((2, 6), (6, 2))
                     for cells in remote_rectangle_patterns(battle, actor, width, height)}.values())


class FiregateChainBlast(FiregateAreaSkill):
    def ai_attack_power(self, battle, actor, payload, target, cells) -> float:
        return 4.0

    def __init__(self) -> None:
        super().__init__("firegate_chain_blast", "六武冢的连锁爆破",
                         "每本人轮一次；全部爆炸点各自按攻4结算伤害，然后移除全部点。",
                         max_uses_per_turn=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = [point.cell for point in blast_points(battle)]
        return {"cells": positions_to_dict(cells), "target_unit_ids": [
            unit.unit_id for unit in _observable_units(battle, actor, cells)],
            "secondary_cells": [], "requires_target": False}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [point.cell for point in blast_points(battle)]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload))

    def queued_payload_metadata(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> dict[str, Any]:
        return {'firegate_point_ids': [point.point_id for point in blast_points(battle)]}

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        hits: dict[Unit, int] = {}
        for point in blast_points(battle):
            for unit in _observable_units(battle, actor, [point.cell]):
                hits[unit] = hits.get(unit, 0) + 1
        value = 0.0
        for unit, count in hits.items():
            if unit.magic_immunity:
                continue
            unshielded = max(0, count - unit.total_shields())
            amount = battle.damage_rule.calculate_damage(4, unit.stat("defense"))
            magnitude = min(unshielded * unit.damage_fraction_after_limits(amount), unit.current_hp) * 100.0
            value += magnitude if unit.player_id != actor.player_id else -magnitude * 1.5
        return value - 20.0 if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        ids = payload.get('firegate_point_ids')
        points = blast_points(battle)
        if ids is not None:
            selected = set(ids)
            points = [point for point in points if point.point_id in selected]
        if points:
            segments = [(point.cell.to_dict(), self.declared_recipient_ids(battle, actor, [point.cell]))
                        for point in points]
            _queue_firegate_chain_segment(battle, actor, self.name, segments, 0,
                                          [point.point_id for point in points])


class FiregateFocusBlast(FiregateAreaSkill):
    def __init__(self) -> None:
        super().__init__("firegate_focus_blast", "六武冢的集中爆破",
                         "范4选一格，以其周围3×3内的爆炸点数量为攻造成伤害，然后移除相关点。",
                         target_mode="cell")

    def cells(self, battle: Battle, actor: Unit) -> list[Position]:
        return battle.cells_within_distance(actor, 4) if actor.position else []

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> Position:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("请选择范4内的集中爆破落格。") from exc
        if cell not in self.cells(battle, actor):
            raise ActionError("集中爆破落格超出范4。")
        return cell

    @staticmethod
    def nearby_points(battle: Battle, cell: Position) -> list[FiregateBlastPoint]:
        return [point for point in blast_points(battle)
                if cell.distance_to(point.cell) <= 1]

    def ai_attack_power(self, battle, actor, payload, target, cells) -> float:
        return float(len(self.nearby_points(battle, cells[0]))) if cells else 0.0

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("x") is not None:
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.cells(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in _observable_units(battle, actor, cells)],
                "secondary_cells": positions_to_dict([point.cell for point in blast_points(battle)]),
                "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.selected(battle, actor, payload)]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload))

    def queued_payload_metadata(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> dict[str, Any]:
        point = self.selected(battle, actor, payload)
        return {'firegate_point_ids': [blast.point_id for blast in self.nearby_points(battle, point)]}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(self.cells(battle, actor), key=lambda cell: self.ai_payload_value(
            battle, actor, {"x": cell.x, "y": cell.y}), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "x": cell.x, "y": cell.y}
                for cell in ranked[:4]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        count = len(self.nearby_points(battle, cell))
        if not count:
            return -1000.0
        value = -12.0
        for unit in _observable_units(battle, actor, [cell]):
            if unit.magic_immunity or unit.total_shields() > 0:
                continue
            amount = battle.damage_rule.calculate_damage(count, unit.stat("defense"))
            magnitude = min(unit.damage_fraction_after_limits(amount), unit.current_hp) * 100.0
            value += magnitude if unit.player_id != actor.player_id else -magnitude * 1.5
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = self.selected(battle, actor, payload)
        points = self.nearby_points(battle, cell)
        if 'firegate_point_ids' in payload:
            selected = set(payload['firegate_point_ids'])
            points = [point for point in points if point.point_id in selected]
        if points:
            targets = self.declared_recipient_ids(battle, actor, [cell])
            _queue_firegate_damage(battle, actor, self.name, self.code, [cell], targets, float(len(points)),
                                   details={'point_ids': [point.point_id for point in points]})


class FiregateClanTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("火门六武冢", "紫炎的霞城中自然回魔且守+1；周围同族使魔上限+1并可代受致命伤。")

    def _battle(self) -> Battle | None:
        ref = getattr(self.owner, "_battle_ref", None)
        return ref() if callable(ref) else None

    def modify_stat(self, stat_name: str, value: float) -> float:
        battle = self._battle()
        owner = self.owner
        if battle is None or owner is None or not owner.alive:
            return value
        if stat_name == "defense" and battle.unit_in_weather("紫炎的霞城", owner):
            return value + 1
        if stat_name == "mana" and clan_neighbors(battle, owner):
            return value + 1
        return value

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and owner.alive and battle.unit_in_weather("紫炎的霞城", owner):
            gained = owner.gain_mana(1)
            if gained:
                battle.log_public_event(f"{owner.name} 在紫炎的霞城中自然回魔+{gained:g}。",
                                        source=owner, target=owner)

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        if present(self.owner):
            self.owner.clamp_mana()

    def on_unit_destroyed(self, battle: Battle, unit: Unit) -> None:
        if present(self.owner):
            self.owner.clamp_mana()
