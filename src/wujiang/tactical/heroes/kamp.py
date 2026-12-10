"""R207 Kamp: lightning areas, target seal, chain and attack aftershock."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill,
    StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AIReactionScoreContext, HeroAIPolicy, ShieldReactionScoring
from wujiang.tactical.heroes.common import (
    is_mana_drain_immune, match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit and unit.alive and not unit.banished and unit.position is not None)


def _visible_enemy(battle: Battle, actor: Unit, unit: Unit) -> bool:
    return (_present(unit) and unit.player_id != actor.player_id
            and battle.unit_can_be_selected(unit, actor=actor)[0])


class KampLightningBlast(Skill):
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("kamp_lightning_blast", "雷电爆破",
                         "费2魔；每本人轮最多2次；范内选3×3区域造成当前攻的技能伤害。",
                         mana_cost=2, max_uses_per_turn=2, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 3, 3)

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return battle.payload_positions(payload, "kamp_declared_cells") or match_payload_pattern(
            payload, self.patterns(battle, actor))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"kamp_declared_cells": positions_to_dict(match_payload_pattern(
            payload, self.patterns(battle, actor)))}

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "范内没有合法3×3区域。"
        if payload and ("cells" in payload or "kamp_declared_cells" in payload):
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, ValueError, TypeError, KeyError):
                return False, "请选择合法3×3区域。"
        return True, ""

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen(battle, actor, payload))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        preview = pattern_selection_preview(patterns)
        covered = {cell for cells in patterns for cell in cells}
        preview.update(target_unit_ids=[unit.unit_id for unit in battle.enemy_units(actor.player_id)
                                        if _visible_enemy(battle, actor, unit)
                                        and any(cell in covered for cell in battle.unit_cells(unit))],
                       secondary_cells=[], requires_target=True)
        return preview

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen(battle, actor, payload)
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        value = -25.0
        power = actor.stat("attack")
        for unit in battle.effect_units_at_cells(cells):
            if (unit.magic_immunity or unit.direct_effects_blocked()
                    or not battle.unit_can_be_selected(unit, actor=actor)[0]):
                continue
            if unit.total_shields():
                benefit = 16.0
            else:
                hits = battle.unit_hit_count_for_cells(unit, cells)
                damage = battle.damage_rule.calculate_damage(power + max(0, hits - 1), unit.stat("defense"))
                benefit = min(unit.current_hp, damage) * 45.0
                if damage >= unit.current_hp:
                    benefit += 55.0
            value += benefit if unit.player_id != actor.player_id else -benefit * 1.6
        return value

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(self.patterns(battle, actor),
                        key=lambda cells: self.ai_payload_value(battle, actor,
                            {"cells": positions_to_dict(cells)}), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in ranked[:4]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen(battle, actor, payload)
        targets = battle.effect_units_at_cells(cells)
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            declared = set(battle.resolving_action.target_unit_ids)
            targets = [unit for unit in targets if unit.unit_id in declared]
        power = actor.stat("attack")
        for target in targets:
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=power, is_skill=True,
                action_name=self.name, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))


class KampThunderSeal(StatusEffect):
    def __init__(self, source_id: str, source_name: str) -> None:
        super().__init__("电闪雷鸣封锁", f"不能对{source_name}使用技能，也不能连锁{source_name}；持续3本人轮。",
                         duration=3, tick_scope="owner_turn_end")
        self.source_id = source_id

    def blocks_skill_payload(self, battle: Battle, actor: Unit, skill: Skill,
                             payload: dict[str, Any] | None) -> tuple[bool, str]:
        if actor is not self.owner or not payload:
            return False, ""
        source = battle.units.get(self.source_id)
        if source is None or source.player_id == actor.player_id:
            return False, ""
        ids = {str(payload.get("target_unit_id") or ""),
               *(str(value) for value in payload.get("target_unit_ids", []))}
        if source.unit_id in ids:
            return True, "电闪雷鸣阻止该单位对坎普使用技能。"
        try:
            targets = skill.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            targets = []
        return (True, "电闪雷鸣阻止该单位对坎普使用技能。") if source in targets else (False, "")


class KampThunderSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("kamp_thunder_seal", "电闪雷鸣",
                         "每3本人轮一次；命中敌人后3本人轮内不能对坎普施技或连锁坎普。",
                         cooldown_turns=3, target_mode="enemy")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _visible_enemy(battle, actor, unit)
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范内没有可见敌方对象。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                unit.unit_id for unit in targets}:
            return False, "电闪雷鸣目标无效。"
        return True, ""

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def reaction_window_timing(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> str:
        return "after"

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.magic_immunity:
            return -1000.0
        if any(isinstance(status, KampThunderSeal) and status.source_id == actor.unit_id
               for status in target.statuses):
            return -35.0
        return 24.0 + 7.0 * sum(skill.is_reaction for skill in target.skills) + target.stat("attack") * 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def blocks_target_reaction(self, battle: Battle, reactor: Unit, queued_action: QueuedAction) -> bool:
        return bool(self.owner is not None and queued_action.actor_id == self.owner.unit_id
                    and any(isinstance(status, KampThunderSeal) and status.source_id == self.owner.unit_id
                            for status in reactor.statuses))

    @staticmethod
    def _resolve(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
        if not _present(target) or not set(battle.unit_cells(target)).intersection(queued.target_cells):
            return
        checked = battle.validate_target(actor, target, action_name="电闪雷鸣",
                                         is_skill=True, is_hostile=True,
                                         ignore_targeting_restrictions=True)
        if checked.cancelled:
            return
        old = next((status for status in checked.target.statuses
                    if isinstance(status, KampThunderSeal)
                    and status.source_id == actor.unit_id), None)
        if old is not None:
            checked.target.remove_status(old, battle)
        checked.target.add_status(KampThunderSeal(actor.unit_id, actor.name), source=actor)
        battle.record_skill_effect(checked.target)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or ""))
        if not _present(target):
            return
        declared = battle.declared_target_position(payload)
        cells = [declared] if declared is not None else battle.unit_cells(target)
        battle.queue_skill_effect_action(actor=actor, display_name=self.name,
            effect_code=self.code, payload={"target_unit_id": target.unit_id,
                                            "target_must_occupy_declared_cell": True},
            target_units=[target], target_cells=cells, include_cell_units=False, hostile=True,
            effect_resolver=self._resolve)


class KampChainLightning(Skill):
    ai_payload_value_owned = True
    requires_direct_unit_target_line = False
    mana_drain = 2

    def __init__(self) -> None:
        super().__init__("kamp_chain_lightning", "闪电链",
                         "费1魔，每本人轮一次；初始范内敌人失去满血1/2并被吸至多2魔，可顺序传给5×5内未命中的其他敌人，最多再4段。",
                         mana_cost=1, max_uses_per_turn=1, target_mode="multi_unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _visible_enemy(battle, actor, unit)]

    def path(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Unit]:
        ids = [str(value) for value in payload.get("target_unit_ids", [])]
        if not ids and payload.get("target_unit_id"):
            ids = [str(payload["target_unit_id"])]
        if not 1 <= len(ids) <= 5 or len(set(ids)) != len(ids):
            raise ActionError("闪电链须按顺序选择1至5名不同敌人。")
        available = {unit.unit_id: unit for unit in self.targets(battle, actor)}
        if any(unit_id not in available for unit_id in ids):
            raise ActionError("闪电链目标已不在场上或不可见。")
        path = [available[unit_id] for unit_id in ids]
        if not battle.unit_target_in_range_and_line(actor, path[0], actor.targeting_range()):
            raise ActionError("闪电链首个目标不在范内。")
        if any(battle.distance_between_units(first, second) > 2
               for first, second in zip(path, path[1:])):
            raise ActionError("闪电链下一对象须在上一对象周围5×5。")
        return path

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not any(battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                   for unit in self.targets(battle, actor)):
            return False, "范内没有可见敌方对象。"
        if payload and (payload.get("target_unit_ids") or payload.get("target_unit_id")):
            try:
                self.path(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        path = self.path(battle, actor, payload)
        return {"kamp_path_ids": [unit.unit_id for unit in path],
                "kamp_first_cells": positions_to_dict(battle.unit_cells(path[0]))}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        # Later recipients enter their own reaction windows only after the
        # preceding link actually lands.
        return self.path(battle, actor, payload)[:1]

    def reaction_window_timing(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> str:
        # Each segment opens its own window, including the first.
        return "after"

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "multi_unit", "min_targets": 1, "max_targets": 5,
                              "prompt": "按闪电传导顺序选择敌人；首人须在范内，后人须在前人周围5×5。"}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        enemies = self.targets(battle, actor)
        starts = [unit for unit in enemies if battle.unit_target_in_range_and_line(
            actor, unit, actor.targeting_range())]
        candidates = []
        for first in starts:
            path = [first]
            while len(path) < 5 and not self._link_blocked(path[-1]):
                choices = [unit for unit in enemies if unit not in path
                           and battle.distance_between_units(path[-1], unit) <= 2]
                if not choices:
                    break
                path.append(max(choices, key=lambda unit: (not self._link_blocked(unit), self._unit_value(unit))))
            candidates.append({"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": self.code,
                               "target_unit_ids": [unit.unit_id for unit in path]})
        return candidates

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @staticmethod
    def _link_blocked(unit: Unit) -> bool:
        return bool(unit.magic_immunity or unit.direct_effects_blocked() or unit.total_shields())

    def _unit_value(self, unit: Unit) -> float:
        if unit.magic_immunity or unit.direct_effects_blocked():
            return 0.0
        if unit.total_shields():
            return 16.0
        drain = 0.0 if is_mana_drain_immune(unit) else min(self.mana_drain, unit.current_mana)
        return min(unit.current_hp, unit.max_health / 2) * 45.0 + drain * 16.0

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            path = self.path(battle, actor, payload)
        except ActionError:
            return -1000.0
        value = -12.0
        for unit in path:
            value += self._unit_value(unit)
            if self._link_blocked(unit):
                break
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def _queue_link(self, battle: Battle, actor: Unit, ids: list[str], index: int,
                    cells: list[Position], previous_cells: list[Position] | None = None) -> None:
        target = battle.units[ids[index]]
        battle.queue_skill_effect_action(
            actor=actor, display_name=self.name, effect_code=self.code,
            payload={"kamp_path_ids": ids, "kamp_index": index,
                     "kamp_previous_cells": positions_to_dict(previous_cells or [])},
            target_units=[target], target_cells=cells, include_cell_units=False, hostile=True,
            effect_resolver=self._resolve_link)

    @staticmethod
    def _finish_chain(battle: Battle, actor: Unit) -> None:
        aftershock = next((trait for trait in actor.traits if isinstance(trait, KampAftershock)), None)
        if aftershock is not None:
            aftershock._queue(battle, actor)

    def _resolve_link(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        ids = queued.payload["kamp_path_ids"]
        index = queued.payload["kamp_index"]
        target = battle.units.get(ids[index])
        occupied = battle.unit_cells(target) if _present(target) else []
        previous_cells = battle.payload_positions(queued.payload, "kamp_previous_cells")
        if (not set(occupied).intersection(queued.target_cells) or target.player_id == actor.player_id
                or (previous_cells and not any(battle.unit_distance_to_cell(target, cell) <= 2
                                               for cell in previous_cells))):
            self._finish_chain(battle, actor)
            return
        ctx = battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=0, raw_damage=target.max_health / 2,
            is_skill=True, action_name="闪电链", tags={"skill", self.code}))
        if ctx.cancelled:
            self._finish_chain(battle, actor)
            return
        lost = 0 if is_mana_drain_immune(target) else target.drain_mana(self.mana_drain)
        actor.gain_mana(lost)
        battle.log_public_event(f"{actor.name} 从 {target.name} 吸取 {lost:g} 魔。", source=actor, target=target)
        if index + 1 < len(ids):
            following = battle.units.get(ids[index + 1])
            if (_present(following) and following.player_id != actor.player_id
                    and any(battle.unit_distance_to_cell(following, cell) <= 2 for cell in occupied)):
                self._queue_link(battle, actor, ids, index + 1, battle.unit_cells(following), occupied)
                return
        self._finish_chain(battle, actor)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        ids = list(payload.get("kamp_path_ids") or [unit.unit_id for unit in self.path(battle, actor, payload)])
        target = battle.units.get(ids[0])
        if not _present(target):
            self._finish_chain(battle, actor)
            return
        cells = battle.payload_positions(payload, "kamp_first_cells") or battle.unit_cells(target)
        self._queue_link(battle, actor, ids, 0, cells)


class KampMeleeDouble(Trait):
    def __init__(self) -> None:
        super().__init__("近身双击", "近身普通攻击时对同一目标再造成一次独立普攻伤害。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], contexts: list[DamageContext],
                                 missed: bool) -> None:
        if (actor is not self.owner or payload.get("kamp_second_hit") or payload.get("allied_heal_attack")
                or not _present(actor)):
            return
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if not _present(target) or battle.distance_between_units(actor, target) != 1:
            return
        battle.queue_skill_effect_action(
            actor=actor, display_name="近身双击", effect_code="kamp_second_hit",
            payload={"target_unit_id": target.unit_id,
                     "attack_power": actor.stat("attack"), "kamp_second_hit": True},
            target_units=[target], target_cells=battle.unit_cells(target), include_cell_units=False,
            effect_resolver=self._resolve_second)

    @staticmethod
    def _resolve_second(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
        if _present(target) and set(battle.unit_cells(target)).intersection(queued.target_cells):
            battle.resolve_damage(DamageContext(
                source=actor, target=target,
                attack_power=float(queued.payload["attack_power"]),
                is_skill=False, action_name="近身双击", tags={"attack", "kamp_second_hit"}))


class KampAftershock(Trait):
    def __init__(self) -> None:
        super().__init__("雷电余波", "每次完成普攻或使用技能后，对周围7×7其他单位造成满血1/16技能伤。")

    @staticmethod
    def cells(battle: Battle, actor: Unit, position: Position | None = None) -> list[Position]:
        return (battle.cells_within_distance(actor, 3) if position is None
                else square_around_cells(battle, battle.unit_cells_at(actor, position), 3))

    def _queue(self, battle: Battle, actor: Unit) -> None:
        if not _present(actor) or actor.innate_traits_suppressed():
            return
        cells = self.cells(battle, actor, getattr(actor, "_resolution_actual_position", None))
        targets = battle.effect_units_at_cells(cells, ignore=actor)
        if targets:
            battle.queue_skill_effect_action(
                actor=actor, display_name="雷电余波", effect_code="kamp_aftershock",
                payload={"damage_by_target": {target.unit_id: target.max_health / 16 for target in targets}},
                target_units=targets, target_cells=cells, include_cell_units=False,
                effect_resolver=self._resolve)

    @staticmethod
    def _resolve(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        damage_by_target = queued.payload["damage_by_target"]
        for target in battle.effect_units_at_cells(queued.target_cells, ignore=actor):
            if target.unit_id not in damage_by_target or target.unit_id not in queued.target_unit_ids:
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=0,
                raw_damage=damage_by_target[target.unit_id], is_skill=True,
                action_name="雷电余波", tags={"skill", "kamp_aftershock"}))

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is self.owner and not payload.get("kamp_second_hit"):
            self._queue(battle, actor)

    def on_own_skill_finished(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if actor is self.owner and skill.code != "kamp_chain_lightning":
            self._queue(battle, actor)


class KampAIPolicy(HeroAIPolicy):
    reaction_score_phase = "after_hidden_source"
    contextual_reaction_codes = frozenset({"light_wall"})

    @staticmethod
    def _friendly_aftershock_cost(battle: Battle, actor: Unit,
                                  position: Position | None = None) -> float:
        if actor.innate_traits_suppressed():
            return 0.0
        cost = 0.0
        cells = KampAftershock.cells(battle, actor, position)
        for ally in battle.effect_units_at_cells(cells, ignore=actor):
            if (ally.player_id != actor.player_id or ally.magic_immunity
                    or ally.direct_effects_blocked() or ally.total_shields()):
                continue
            damage = ally.max_health / 16
            cost += min(damage, ally.current_hp) * 45.0
            if damage >= ally.current_hp:
                cost += 300.0
        return cost

    def final_attack_bonus(self, battle: Battle, actor: Unit, target: Unit,
                           payload: dict, shared: Any) -> float:
        return -self._friendly_aftershock_cost(battle, actor)

    def contextual_reaction_score(self, context: AIReactionScoreContext) -> float | None:
        if context.code != "light_wall":
            return None
        score = ShieldReactionScoring().score(context)
        return score - self._friendly_aftershock_cost(context.battle, context.actor)

    def skill_score_bonus(self, battle: Battle, actor: Unit, action: dict,
                          payload: dict, score: float) -> float:
        position = None
        if payload.get("skill_code") == "fly_leap" and "x" in payload and "y" in payload:
            position = Position(int(payload["x"]), int(payload["y"]))
        bonus = -self._friendly_aftershock_cost(battle, actor, position)
        if payload.get("skill_code") == "pierce" and (free := actor.skill_map().get("chess_synergy_pierce")):
            equivalent = {**payload, "skill_code": free.code}
            if (free.can_use(battle, actor, equivalent)[0]
                    and free.mana_cost_for_payload(battle, actor, equivalent)
                    < actor.get_skill("pierce").mana_cost_for_payload(battle, actor, payload)):
                bonus -= 1e-6
        return bonus

    def move_candidate_score_bonus(self, battle: Battle, actor: Unit, destination: Position) -> float:
        current_cost = self._friendly_aftershock_cost(battle, actor)
        if current_cost < 300.0 or self._friendly_aftershock_cost(battle, actor, destination) >= 300.0:
            return 0.0
        chain = actor.get_skill("kamp_chain_lightning")
        if not Skill.can_use(chain, battle, actor)[0]:
            return 0.0
        reach = actor.targeting_range()
        origins = battle.unit_cells_at(actor, destination)
        can_chain = any(
            not chain._link_blocked(target)
            and any(origin.distance_to(cell) <= reach and battle.cells_are_straight_aligned(origin, cell)
                    for origin in origins for cell in battle.unit_cells(target))
            for target in chain.targets(battle, actor)
        )
        return 60.0 if can_chain else 0.0
