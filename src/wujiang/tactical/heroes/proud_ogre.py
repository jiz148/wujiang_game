"""R199 高傲食人魔: permanent speed investment and allied rally control."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import (
    ActionError, Battle, Position, QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import payload_direction, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS, square_around_cells
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient
from wujiang.tactical.prediction import direct_scoring


_call_scoring = ContextVar("ogre_call_candidate_scoring", default=None)


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


class OgreHormoneStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("激素增速", "本场速+1；同名状态可叠加。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name == "speed" else value


class OgreHormoneSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    offensive_skills = frozenset({"pierce", "chain_pull", "drain_mana", "ogre_eye", "ogre_tripwire", "ogre_onslaught"})

    def __init__(self) -> None:
        super().__init__("ogre_hormone", "激素", "费1.5魔，永久速+1，可叠加。",
                         mana_cost=1.5, target_mode="self")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def _offense_from(self, battle: Battle, actor: Unit, destination: Position, *,
                      baseline: dict[str, set[frozenset[str]]] | None = None) -> set[tuple[str, frozenset[str]]]:
        from wujiang.tactical.rooms import ai
        from wujiang.tactical.rooms.ai_probe import ai_probe_rollback

        opportunities: set[tuple[str, frozenset[str]]] = set()
        profile = ai.difficulty_profile("standard")
        with isolated_ids(), ai_probe_rollback(battle):
            if destination != actor.position:
                try:
                    declaration = battle.build_queued_action({"type": "move", "unit_id": actor.unit_id,
                                                               **destination.to_dict()})
                    path = battle.payload_positions(declaration.payload, "path")
                    movement = battle.move_unit(actor, destination, path=path or None)
                except ActionError:
                    return opportunities
                if movement.cancelled or actor.position != destination or not _present(actor):
                    return opportunities
            actions = battle.basic_attack_action_entries(actor)
            actions.extend(battle.skill_action_entry(actor, skill) for skill in actor.action_skills()
                           if skill.code in self.offensive_skills)
            for action in actions:
                if not action["available"]:
                    continue
                if action["kind"] == "attack":
                    code = "attack"
                    candidates = ai.build_attack_candidates(battle, actor, action, profile)
                elif action["code"] in self.offensive_skills:
                    code = action["code"]
                    candidates = ai.build_skill_candidates(battle, actor, action, profile, instant_only=False)
                else:
                    continue
                for candidate in candidates:
                    if candidate.score <= 0:
                        continue
                    try:
                        declared = battle.build_queued_action(candidate.payload)
                    except ActionError:
                        continue
                    enemies = frozenset(unit_id for unit_id in declared.target_unit_ids
                                        if battle.units[unit_id].player_id != actor.player_id)
                    if not enemies or (baseline is not None and
                                       any(previous >= enemies for previous in baseline.get(code, ()))):
                        continue
                    opportunities.add((code, enemies))
                    if baseline is not None:
                        return opportunities
        return opportunities

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        from wujiang.tactical.rooms import ai
        from wujiang.tactical.rooms.ai_probe import ai_probe_rollback

        origin = actor.position
        available_distance = actor.remaining_normal_move_distance(battle)
        post_dose_mana = actor.current_mana - self.mana_cost_for_payload(battle, actor, payload)
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if _present(enemy) and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        if (origin is None or self.uses_this_turn or post_dose_mana < 1 or not enemies
                or actor.cannot_move or actor.cannot_normal_move or available_distance <= 0):
            return -1000.0
        baseline = [origin, *ai.ai_reachable_positions(battle, actor, max_distance=available_distance,
                                                       use_movement_cost=True)]
        baseline_cells = set(baseline)
        max_offensive_distance = max(5, actor.targeting_range())

        def near_enemy(cell: Position) -> bool:
            return any(battle.unit_distance_to_cell(enemy, cell) <= max_offensive_distance for enemy in enemies)

        with isolated_ids(), ai_probe_rollback(battle):
            actor.current_mana = post_dose_mana
            actor.add_status(OgreHormoneStatus(), source=actor)
            boosted = ai.ai_reachable_positions(battle, actor, max_distance=actor.remaining_normal_move_distance(battle),
                                                 use_movement_cost=True)
            extended = [cell for cell in boosted if cell not in baseline_cells and near_enemy(cell)]
        if not extended:
            return -1000.0

        existing: dict[str, set[frozenset[str]]] = {}
        for cell in baseline:
            if near_enemy(cell):
                for code, targets in self._offense_from(battle, actor, cell):
                    existing.setdefault(code, set()).add(targets)

        with isolated_ids(), ai_probe_rollback(battle):
            actor.current_mana = post_dose_mana
            actor.add_status(OgreHormoneStatus(), source=actor)
            for cell in extended:
                if self._offense_from(battle, actor, cell, baseline=existing):
                    return 25.0
        return -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(OgreHormoneStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 使用激素，速永久+1。", source=actor)


class OgreCallSacrifice(StatusEffect):
    LABELS = {"attack": "攻", "defense": "守", "speed": "速",
              "attack_range": "范", "mana": "魔上限"}

    def __init__(self, stat_name: str) -> None:
        super().__init__(f"召集代价·{self.LABELS[stat_name]}",
                         f"本场{self.LABELS[stat_name]}−1；同名代价可叠加。")
        self.stat_name = stat_name

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value - 1 if stat_name == self.stat_name else value


class OgreCallSkill(Skill):
    """Choose a stat and friendly recipient, then its landing via owned prompt."""
    public_option_text = "本场自身{choice}，将另一名友军移到自己周围的合法格。"

    is_displacement_skill = True
    requires_damage_choice = True
    requires_direct_unit_target_line = False
    ai_payload_value_owned = True
    ai_optional_choice_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("ogre_call", "召集",
                         "本场牺牲攻/守/速/范或魔上限1点，选择其他友军并把它移到本体周围合法格。",
                         target_mode="ally")

    def moves_owner_on_use(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any] | None) -> bool:
        return False

    @staticmethod
    def _stats(actor: Unit) -> list[str]:
        return [stat for stat in OgreCallSacrifice.LABELS
                if actor.stat(stat) > (0 if stat == "mana" else 1)]

    @staticmethod
    def _landings(battle: Battle, actor: Unit, ally: Unit) -> list[Position]:
        body = set(battle.unit_cells(actor))
        ring = set(square_around_cells(battle, body, 1)) - body
        anchors = {Position(cell.x - dx, cell.y - dy)
                   for cell in ring for dx, dy in ally.footprint_offsets}
        return [cell for cell in sorted(anchors, key=lambda item: (item.y, item.x))
                if cell != ally.position
                and battle.can_place_unit(ally, cell, ignore=ally, mover=ally)
                and any(part in ring for part in battle.unit_cells_at(ally, cell))]

    def _allies(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [ally for ally in battle.player_units(actor.player_id)
                if ally.unit_id != actor.unit_id and _present(ally)
                and battle.unit_can_be_selected(ally, actor=actor)[0]
                and self._landings(battle, actor, ally)]

    def _selection(self, battle: Battle, actor: Unit,
                   payload: dict[str, Any]) -> tuple[str, Unit]:
        stat = str(payload.get("option_code") or payload.get("stat_name") or "")
        ally = battle.units.get(str(payload.get("target_unit_id") or ""))
        if stat not in self._stats(actor):
            raise ActionError("召集必须选择尚可降低的能力值。")
        if ally not in self._allies(battle, actor):
            raise ActionError("召集必须选择有合法落格的其他友军。")
        return stat, ally

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self._stats(actor) or not self._allies(battle, actor):
            return False, "当前没有可支付的能力值或可召集友军。"
        if payload and any(key in payload for key in ("option_code", "stat_name", "target_unit_id")):
            try:
                self._selection(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        allies = self._allies(battle, actor)
        stats = self._stats(actor)
        return {"cells": positions_to_dict([cell for ally in allies for cell in battle.unit_cells(ally)]),
                "target_unit_ids": [ally.unit_id for ally in allies],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": True,
                              "prompt": "先选永久牺牲的能力，再选友军；结算时选择本体周围落格。",
                              "options": [{"code": stat, "label": OgreCallSacrifice.LABELS[stat] + "−1"}
                                          for stat in stats]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self._selection(battle, actor, payload)[1]]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "option_code": stat, "target_unit_id": ally.unit_id}
                for ally in self._allies(battle, actor) for stat in self._stats(actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @staticmethod
    def _nearest_enemy_distance(battle: Battle, actor: Unit, cell: Position) -> int:
        return min((battle.unit_distance_to_cell(enemy, cell)
                    for enemy in battle.enemy_units(actor.player_id) if _present(enemy)), default=10**9)

    @staticmethod
    def _under_lethal_pressure(battle: Battle, ally: Unit) -> bool:
        from wujiang.tactical.rooms.ai import r19_incoming_position_risk

        if not any(_present(enemy) and not enemy.cannot_attack
                   and battle.distance_between_units(enemy, ally) <= enemy.normal_move_distance() + enemy.targeting_range()
                   for enemy in battle.enemy_units(ally.player_id)):
            return False
        risk = r19_incoming_position_risk(battle, ally, until_next_enemy_end=True)
        return risk + 1e-9 >= 90 + 100 * ally.current_hp

    def _safe_landing(self, battle: Battle, ally: Unit, cell: Position) -> bool:
        from wujiang.tactical.rooms.ai_probe import ai_probe_rollback

        with ai_probe_rollback(battle):
            ally.position = cell
            return not self._under_lethal_pressure(battle, ally)

    @contextmanager
    def ai_candidate_score_scope(self, battle: Battle, actor: Unit):
        if not direct_scoring():
            yield
            return
        token = _call_scoring.set((self, battle, actor, {}))
        try:
            yield
        finally:
            _call_scoring.reset(token)

    def _ally_benefit(self, battle: Battle, actor: Unit, ally: Unit) -> float:
        before = self._nearest_enemy_distance(battle, actor, ally.position)
        landings = self._landings(battle, actor, ally)
        best = min(self._nearest_enemy_distance(battle, actor, cell) for cell in landings)
        attack_window = (best <= ally.stat("speed") + ally.targeting_range()
                         and before > ally.stat("speed") + ally.targeting_range())
        benefit = 60 if attack_window else max(0, before - best) * 5
        if self._under_lethal_pressure(battle, ally) and any(self._safe_landing(battle, ally, cell) for cell in landings):
            benefit = max(90, benefit)
        return benefit

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            stat, ally = self._selection(battle, actor, payload)
        except ActionError:
            return -1000.0
        scope = _call_scoring.get()
        if scope is not None and scope[:3] == (self, battle, actor):
            benefits = scope[3]
            if ally.unit_id not in benefits:
                benefits[ally.unit_id] = self._ally_benefit(battle, actor, ally)
            benefit = benefits[ally.unit_id]
        else:
            benefit = self._ally_benefit(battle, actor, ally)
        sacrifice = {"attack": 31, "defense": 31, "speed": 25,
                     "attack_range": 30, "mana": 18}[stat]
        value = benefit - sacrifice
        return value if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if context.get("ogre_call_source") != actor.unit_id:
            return None
        ally = battle.units.get(str(context.get("ally_unit_id") or ""))
        if ally is None:
            return -1000.0
        x, y = (int(part) for part in choice.split(",", 1))
        cell = Position(x, y)
        distance = self._nearest_enemy_distance(battle, actor, cell)
        access = 30 if distance <= ally.stat("speed") + ally.targeting_range() else 0
        rescue = 90 if self._under_lethal_pressure(battle, ally) and self._safe_landing(battle, ally, cell) else 0
        return access - distance * 3 + rescue

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            stat, ally = self._selection(battle, actor, payload)
        except ActionError:
            battle.log_public_event("召集目标或能力选择已失效。", source=actor)
            return
        checked = battle.validate_target(actor, ally, action_name=self.name,
                                         is_skill=True, is_hostile=False, record_effect_on_validation=False)
        if checked.cancelled:
            return
        ally = checked.target
        options = [f"{cell.x},{cell.y}" for cell in self._landings(battle, actor, ally)]
        chosen = battle.optional_position_choice(
            actor, options, action_name=f"召集：选择{ally.name}周围落格",
            kind="required_placement",
            choice_context={"ogre_call_source": actor.unit_id, "ally_unit_id": ally.unit_id})
        if chosen not in options:
            return
        x, y = (int(part) for part in chosen.split(",", 1))
        destination = Position(x, y)
        try:
            movement = battle.move_unit(ally, destination, via_skill=True, forced=True,
                                        allow_anywhere=True, max_distance=max(battle.width, battle.height),
                                        tags={self.code, "teleport"})
        except ActionError:
            battle.log_public_event("召集落格已失效。", source=actor, target=ally)
            return
        if movement.cancelled or movement.end != destination:
            return
        actor.add_status(OgreCallSacrifice(stat), source=actor)
        if stat == "mana":
            actor.clamp_mana()
        battle.record_skill_effect(ally)
        battle.log_public_event(f"{actor.name} 牺牲{OgreCallSacrifice.LABELS[stat]}1点召集{ally.name}。",
                                source=actor, target=ally)


class OgreTargetSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def directly_damages_on_use(self) -> bool:
        return False

    def ai_control_recipient(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit | None:
        try:
            target = battle.effect_recipient(self.selected(battle, actor, payload))
        except ActionError:
            return None
        if target.magic_immunity or target.direct_effects_blocked() or target.skill_non_damage_effects_blocked():
            return None
        return target

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        if battle.is_declared_resolution(actor, payload, {"skill", "reaction_skill"}):
            target = battle.units.get(str(payload.get("resolved_target_unit_id") or ""))
            if _present(target) and target.player_id != actor.player_id:
                return target
            raise ActionError(f"{self.name}没有命中合法敌方单位。")
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError(f"{self.name}需要选择当前范内的敌方单位。")
        return target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "当前范内没有可选敌人。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self.selected(battle, actor, payload)]

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {**super().queued_payload_metadata(battle, actor, payload), "ignore_shield": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id,
                 "x": target.position.x, "y": target.position.y}
                for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class OgreSkillLock(StatusEffect):
    def __init__(self) -> None:
        super().__init__("食人魔魔眼封技", "接下来三个本人轮不能使用技能。",
                         duration=3, tick_scope="owner_turn_end")

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, "食人魔的魔眼禁止使用技能。") if actor is self.owner else (False, "")


class OgreEyeSkill(OgreTargetSkill):
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("ogre_eye", "食人魔的魔眼",
                         "本场一次，破魔，没有伤害。命中的敌人三个本人回合内不能使用技能。",
                         max_uses_per_battle=1, target_mode="unit")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = self.ai_control_recipient(battle, actor, payload)
        if target is None or target.has_status("食人魔魔眼封技"):
            return -1000.0
        usable = sum(skill.timing in {"active", "passive", "reaction", "instant"}
                     for skill in target.action_skills())
        return 35.0 + 15.0 * usable if usable else -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        recipient = piercing_nondamage_recipient(
            battle, actor, target, action_name=self.name, code=self.code)
        if recipient is not None:
            recipient.add_status(OgreSkillLock(), source=actor)
            battle.log_public_event(f"{recipient.name} 被魔眼封住技能三轮。",
                                    source=actor, target=recipient)


class OgreTripwireLock(StatusEffect):
    def __init__(self) -> None:
        super().__init__("绊马索禁移", "至下一本人轮结束前不能移动。",
                         duration=1, tick_scope="owner_turn_end")

    def can_use_normal_move(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        return (False, "绊马索期间不能移动。") if actor is self.owner else (True, "")

    def blocks_unit_movement(self, battle: Battle, unit: Unit) -> bool:
        return unit is self.owner


class OgreTripwireSkill(OgreTargetSkill):
    def __init__(self) -> None:
        super().__init__("ogre_tripwire", "绊马索",
                         "每三个本人回合一次，破魔，追踪回避，没有伤害。命中后至目标下个本人回合结束前不能移动。",
                         cooldown_turns=3, target_mode="unit")

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {**super().queued_payload_metadata(battle, actor, payload), "track_evasion_movement": True}

    def redirect_queued_action(self, battle: Battle, queued: QueuedAction) -> None:
        actor = self.owner
        payload = queued.payload
        if (actor is None or queued.actor_id != actor.unit_id or queued.action_type != "skill"
                or payload.get("skill_code") != self.code or not payload.get("completed_evasion_unit_ids")):
            return
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if not _present(target) or battle.effect_recipient(target).unit_id not in payload["completed_evasion_unit_ids"]:
            return
        cell = battle.declared_cell_for_target(actor, target, {})
        if cell is not None:
            payload.update(declared_target_x=cell.x, declared_target_y=cell.y, x=cell.x, y=cell.y)
            queued.target_cells = battle.unit_cells(target)
            battle.log_public_event(f"{actor.name} 的绊马索追踪 {target.name} 的回避落点。", source=actor, target=target)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = self.ai_control_recipient(battle, actor, payload)
        if target is None or target.cannot_move or target.has_status("绊马索禁移"):
            return -1000.0
        return 24.0 + 6.0 * target.stat("speed")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        recipient = piercing_nondamage_recipient(
            battle, actor, target, action_name=self.name, code=self.code,
            cannot_evade=True)
        if recipient is not None:
            recipient.add_status(OgreTripwireLock(), source=actor)
            battle.log_public_event(f"{recipient.name} 被绊马索困住至下个本人轮结束。",
                                    source=actor, target=recipient)


def _resolve_onslaught_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    if not _present(actor):
        return
    cells = battle.payload_positions(queued.payload, "attack_cells")
    for target in battle.effect_units_at_cells(cells):
        if target is actor or not _present(target):
            continue
        battle.resolve_attack_damage(
            actor, target, action_name="猛攻", tags={"ogre_onslaught", "area_attack"},
            payload={"queued_resolution": True, "reaction_attack": True,
                     "attack_cells": positions_to_dict(cells),
                     "area_attack": True, "single_hit_per_recipient": True})


class OgreOnslaughtSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("ogre_onslaught", "猛攻",
                         "每2本人轮一次；选择方向，连续进行三次可连锁的独立普通攻击。",
                         cooldown_turns=2, target_mode="cell")

    def aim(self, battle: Battle, actor: Unit,
            payload: dict[str, Any]) -> Position:
        if actor.position is None:
            raise ActionError("猛攻施术者不在场上。")
        dx, dy = payload_direction(payload)
        line = battle.line_positions(actor.position, (dx, dy), actor.targeting_range())
        if "x" in payload or "y" in payload:
            if payload.get("x") is None or payload.get("y") is None:
                raise ActionError("请选择完整的猛攻坐标。")
            cell = Position(int(payload["x"]), int(payload["y"]))
        else:
            cell = actor.position.offset(dx, dy)
        if cell not in line:
            raise ActionError("请选择当前范内且与方向一致的猛攻格。")
        return cell

    def aims(self, battle: Battle, actor: Unit) -> list[tuple[Position, dict[str, int]]]:
        if actor.position is None:
            return []
        reach = actor.targeting_range()
        return [(cell, {"dx": dx, "dy": dy}) for dx, dy in ALL_DIRECTIONS
                for cell in battle.line_positions(actor.position, (dx, dy), reach)]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        aims = self.aims(battle, actor)
        return {"cells": positions_to_dict([cell for cell, _ in aims]), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "cell_direction", "directions_by_cell": {
                    f"{cell.x},{cell.y}": [dict(direction, label=f'{direction["dx"]:+d},{direction["dy"]:+d}')]
                    for cell, direction in aims}}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [self.aim(battle, actor, payload)]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells([self.aim(battle, actor, payload)])
                if unit is not actor]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and any(key in payload for key in ("direction", "dx", "dy", "x", "y")):
            try:
                self.aim(battle, actor, payload)
            except (ActionError, ValueError, TypeError) as exc:
                return False, str(exc)
        return True, ""

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y, "direction": direction}
                for cell, direction in self.aims(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            targets = self.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, ValueError, TypeError):
            return -1000.0
        value = -22.0
        for target in targets:
            if target.physical_immunity:
                continue
            amount = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            sign = 1.0 if target.player_id != actor.player_id else -1.3
            value += sign * min(target.current_hp, amount * max(0, 3 - target.total_shields())) * 140.0
        return value if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if battle.is_declared_resolution(actor, payload, {"skill"}):
            cell, = battle.resolving_action.target_cells
        else:
            cell = self.aim(battle, actor, payload)
        for index in range(1, 4):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"猛攻第{index}击",
                effect_code="ogre_onslaught_hit", target_cells=[cell],
                payload={"attack_cells": positions_to_dict([cell]), "refresh_cell_targets": True},
                effect_resolver=_resolve_onslaught_hit,
                segment_index=index, segment_count=3)


class ProudOgreVictoryTrait(Trait):
    def __init__(self) -> None:
        super().__init__("食人魔傲胜", "每由本体击毁一个单位，重置魔眼，守+1并恢复满血满魔。")
        self.defense_growth = 0

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.defense_growth if stat_name == "defense" else value

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        owner = self.owner
        if not _present(owner) or source_unit_id != owner.unit_id or destroyed_unit is owner:
            return
        self.defense_growth += 1
        eye = owner.skill_map().get("ogre_eye")
        if eye is not None:
            eye.uses_this_battle = 0
            eye.cooldown_remaining = 0
        owner.heal_fraction(owner.max_health, ignore_effect_immunity=True)
        owner.gain_mana(owner.max_mana())
        battle.log_public_event(f"{owner.name} 击毁单位，守+1并恢复满血满魔；魔眼已重置。",
                                source=owner, target=destroyed_unit)
