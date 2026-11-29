"""R274 Hoopa origin reaction and turn-start sacrifice."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, Position, QueuedAction, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import payload_direction, positions_to_dict
from wujiang.tactical.heroes.mechanics.mana_point_cost import ManaPointCostSkill


class HupaTurnSacrifice(Trait):
    """Offer one allied sacrifice on every actual hero turn, once per display name."""

    ai_optional_choice_owned = True
    requires_initial_turn_choice = True
    requires_turn_start_choice = True

    def __init__(self) -> None:
        super().__init__("胡帕轮初献祭", "每回合开始可破坏周围5×5一名己方单位，魔力点和魔各+1；本场不可重复献祭同名单位。")
        self.sacrificed_names: set[str] = set()

    def candidates(self, battle: Battle) -> list[Unit]:
        owner = self.owner
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or battle.units.get(owner.unit_id) is not owner):
            return []
        origins = battle.unit_cells(owner)
        return [unit for unit in battle.player_units(owner.player_id)
                if unit is not owner and unit.alive and not unit.banished
                and unit.position is not None and unit.name not in self.sacrificed_names
                and any(source.distance_to(cell) <= 2
                        for source in origins for cell in battle.unit_cells(unit))]

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if owner is None or battle.winner is not None:
            return
        candidates = self.candidates(battle)
        if not candidates:
            return
        choice = battle.optional_position_choice(
            owner, [unit.unit_id for unit in candidates],
            action_name="胡帕轮初献祭：选择周围己方单位（可放弃）",
            kind="optional_unit_selection",
            choice_context={"source_unit_id": owner.unit_id,
                            "trait_name": self.name, "turn_unit_id": active_unit.unit_id},
        )
        victim = next((unit for unit in candidates if unit.unit_id == choice), None)
        if victim is None or victim not in self.candidates(battle):
            return
        self.sacrificed_names.add(victim.name)
        victim.current_hp = 0
        victim.alive = False
        victim._destroying_source_unit_id = owner.unit_id
        battle.log_public_event(f"{owner.name} 献祭了 {victim.name}。", source=owner, target=victim)
        battle.cleanup_dead_units()
        if owner.alive and battle.units.get(owner.unit_id) is owner:
            gained_points = owner.gain_mana_points(1)
            gained_mana = owner.gain_mana(1)
            battle.log_public_event(
                f"{owner.name} 因献祭获得 {gained_points} 魔力点、{gained_mana} 魔。",
                source=owner, target=owner,
            )

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (actor is not self.owner or prompt.get("kind") != "optional_unit_selection"
                or context.get("trait_name") != self.name
                or context.get("source_unit_id") != actor.unit_id):
            return None
        victim = battle.units.get(choice)
        if victim not in self.candidates(battle):
            return -1000.0
        point_room = max(0.0, min(1.0, getattr(actor, "max_mana_points", float("inf")) - actor.mana_points))
        mana_room = max(0.0, min(1.0, actor.stat("mana") - actor.current_mana))
        resource_value = 45.0 * point_room + 15.0 * mana_room
        if resource_value <= 0:
            return -1000.0
        hp_fraction = victim.current_hp / max(0.25, victim.max_health)
        asset_cost = (20.0 if victim.is_summon or victim.is_clone else 85.0)
        asset_cost += victim.level * 9.0 + hp_fraction * 12.0
        return resource_value - asset_cost

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["sacrificed_names"] = sorted(self.sacrificed_names)
        return data


class HupaOriginNegation(StatusEffect):
    """Cancel exactly one already declared enemy skill after its chain closes."""

    def __init__(self, declaration_id: str) -> None:
        super().__init__("原力无效", "这一声明的敌方技能发动无效。")
        self.declaration_id = declaration_id
        self.expires_after_declaration_id = declaration_id

    def declared_action_failure_reason(self, battle: Battle,
                                       queued_action: QueuedAction) -> str | None:
        if (queued_action.action_type == "skill"
                and queued_action.payload.get("declaration_id") == self.declaration_id):
            return "原力"
        return None


class HupaOriginSkill(ManaPointCostSkill):
    ai_reaction_score_phase = "after_hidden_source"
    ai_reaction_simulation_bonus = 10.0
    ai_owned_reaction_only = True
    reacts_to_unaffected_enemy_skill = True

    def __init__(self) -> None:
        super().__init__("hupa_origin", "原力",
                         "随时费1魔力点；使敌方一次已声明的技能发动无效。",
                         mana_point_cost=1, timing="instant")

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued_action)
        if not ok:
            return ok, reason
        if actor.mana_points < 1:
            return False, "魔力点不足。"
        if (queued_action.action_type != "skill"
                or queued_action.source_player_id == actor.player_id):
            return False, "原力只能使敌方一次技能发动无效。"
        return True, ""

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
        source = battle.units.get(queued_action.actor_id)
        return {"cells": [cell.to_dict() for cell in battle.unit_cells(source)] if source else [],
                "target_unit_ids": [source.unit_id] if source else [],
                "secondary_cells": [], "requires_target": False}

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id,
                 "action_code": self.code}]

    def ai_lightweight_reaction_candidates(
        self, battle: Battle, actor: Unit, queued_action: QueuedAction,
    ) -> list[tuple[float, dict[str, Any]]]:
        if not self.can_react_to(battle, actor, queued_action)[0]:
            return []
        score = self._threat_score(battle, actor, queued_action)
        if score <= 0:
            return []
        return [(score, self.ai_reaction_payloads(battle, actor, queued_action, {})[0])]

    @staticmethod
    def _threat_score(battle: Battle, actor: Unit, queued_action: QueuedAction) -> float:
        affected = [unit for unit in battle.player_units(actor.player_id)
                    if unit.alive and unit.position is not None
                    and (unit.unit_id in queued_action.target_unit_ids
                         or set(battle.unit_cells(unit)).intersection(queued_action.target_cells))]
        if affected:
            return 110.0 if any(unit.current_hp <= 0.5 for unit in affected) else 75.0
        source = battle.units.get(queued_action.actor_id)
        skill = (source.skill_map().get(str(queued_action.payload.get("skill_code") or ""))
                 if source is not None else None)
        if skill is None:
            return 0.0
        # Buffs and summons have no opposing target IDs, yet canceling the
        # declaration still denies their effect. Save the last point for scarce
        # cases unless this is a limited or costly skill.
        limited = (skill.is_ultimate or skill.max_uses_per_turn is not None
                   or skill.max_uses_per_battle is not None or skill.cooldown_turns > 0)
        if not limited and skill.mana_cost < 1:
            return 0.0
        return (68.0 if limited else 48.0) + (22.0 if skill.is_ultimate else 0.0) - (
            18.0 if actor.mana_points <= 1 else 0.0)

    def ai_reaction_score(self, context: Any) -> float:
        simulated = context.simulated_reaction(self, 10.0)
        return max(simulated, self._threat_score(context.battle, context.actor,
                                                  context.queued_action))

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any],
              queued_action: QueuedAction) -> None:
        declaration_id = str(queued_action.payload.get("declaration_id") or "")
        source = battle.units.get(queued_action.actor_id)
        if source is not None and declaration_id:
            source.add_status(HupaOriginNegation(declaration_id), source=actor)
        battle.log_public_event(
            f"{actor.name} 以【原力】使 {queued_action.display_name} 发动无效。",
            source=actor, target=source,
        )

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("原力只能在敌方技能的连锁窗口使用。")


_DIRECTIONS = tuple((dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dx or dy)


class HupaRingSkill(Skill):
    """A full-board, direction-selected, shield-piercing teleport that keeps stealth."""

    requires_direct_unit_target_line = False
    preserves_stealth_on_use = True
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hupa_ring", "胡帕的圆环",
                         "每2本人轮一次；不解除隐身，任选场上单位（包括隐身），破魔命中后沿选定方向尽量瞬移5格。",
                         cooldown_turns=2, target_mode="unit", direction_mode="required")

    @staticmethod
    def direction(payload: dict[str, Any]) -> tuple[int, int] | None:
        try:
            direction = payload_direction(payload)
        except (KeyError, TypeError, ValueError):
            return None
        return direction if direction in _DIRECTIONS else None

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if unit.alive and unit.position is not None and not unit.banished
                and not getattr(unit, "is_terrain", False)
                and battle.unit_can_be_selected(unit, actor=actor, ignore_stealth=True)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "场上没有可用圆环影响的单位。"
        if payload and payload.get("target_unit_id"):
            if str(payload["target_unit_id"]) not in {unit.unit_id for unit in targets}:
                return False, "圆环目标不在场上。"
            if self.direction(payload) is None:
                return False, "圆环必须选择八方向之一。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_direction", "directions": [
                    {"dx": dx, "dy": dy, "label": f"{dx:+d},{dy:+d}"} for dx, dy in _DIRECTIONS]}}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ignores_stealth_for_payload(self, battle: Battle, actor: Unit,
                                    payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"ignore_shield": True, "ignore_stealth": True}

    @staticmethod
    def landing(battle: Battle, target: Unit,
                direction: tuple[int, int]) -> Position | None:
        if target.position is None:
            return None
        for distance in range(5, 0, -1):
            cell = target.position.offset(direction[0] * distance, direction[1] * distance)
            if (battle.in_bounds(cell)
                    and all(status.allows_unit_position(battle, target, cell)
                            for status in target.statuses)
                    and battle.can_place_unit(target, cell, ignore=target, mover=target)):
                return cell
        return target.position

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "direction": {"dx": dx, "dy": dy}}
                for target in self.targets(battle, actor) for dx, dy in _DIRECTIONS]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        direction = self.direction(payload)
        if target not in self.targets(battle, actor) or direction is None:
            return -1000.0
        if (target.magic_immunity or target.skill_non_damage_effects_blocked()
                or (target is not actor and target.direct_effects_blocked())):
            return -1000.0
        destination = self.landing(battle, target, direction)
        if destination is None or destination == target.position:
            return -1000.0
        opponents = [unit for unit in battle.all_units() if unit.alive and unit.position is not None
                     and not unit.banished and unit is not target
                     and unit.player_id != target.player_id]
        if not opponents:
            return -1000.0
        before = min(target.position.distance_to(unit.position) for unit in opponents)
        after = min(destination.distance_to(unit.position) for unit in opponents)
        threatened = target.current_hp <= 0.5 or target.stat("defense") < 2
        desired = after - before if target.player_id == actor.player_id or not threatened else before - after
        if target.player_id != actor.player_id and not threatened:
            desired = after - before
        return 18.0 + desired * 14.0 if desired >= 2 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload, ignore_stealth=True)
        direction = self.direction(payload)
        if target not in self.targets(battle, actor) or direction is None:
            return
        if target.direct_effects_blocked():
            return
        hostile = target.player_id != actor.player_id
        checked = battle.validate_target(
            actor, target, action_name=self.name, is_skill=True,
            is_hostile=hostile, ignore_shield=True, resolve_defenses=False,
            damage_target=False, tags={"skill", self.code, "displacement"},
        )
        if checked.cancelled:
            battle.log_public_event(checked.reason, source=actor, target=target)
            return
        target = checked.target
        if hostile and target.total_shields() > 0:
            target.consume_one_shield()
            battle.log_public_event(f"{target.name} 的 1 层护盾被【{self.name}】贯穿并打碎。",
                                    source=actor, target=target)
        if hostile and target.dodge_charges > 0 and not checked.cannot_evade:
            target.dodge_charges -= 1
            battle.log_public_event(f"{target.name} 闪避了【{self.name}】。",
                                    source=actor, target=target)
            return
        if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=self.name):
            return
        battle.record_skill_effect(target)
        destination = self.landing(battle, target, direction)
        if destination is None or destination == target.position:
            battle.log_public_event(f"{target.name} 没有可用的圆环落点。", source=actor, target=target)
            return
        try:
            battle.move_unit(target, destination, via_skill=True, forced=True,
                             allow_anywhere=True, max_distance=5,
                             tags={self.code, "displacement", "teleport"})
        except ActionError as exc:
            battle.log_public_event(f"{target.name} 未能经圆环瞬移：{exc}", source=actor, target=target)
            return
        battle.log_public_event(f"{actor.name} 使 {target.name} 经圆环瞬移至 ({destination.x},{destination.y})。",
                                source=actor, target=target)
