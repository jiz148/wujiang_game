"""R199 高傲食人魔: permanent speed investment and allied rally control."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, Position, QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import payload_direction, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS, square_around_cells
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient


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

    def __init__(self) -> None:
        super().__init__("ogre_hormone", "激素", "费1.5魔，永久速+1，可叠加。",
                         mana_cost=1.5, target_mode="self")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if (self.uses_this_turn or actor.current_mana < 2.5
                or actor.remaining_normal_move_distance(battle) <= 0):
            return -1000.0
        now = int(actor.stat("speed")) + actor.targeting_range()
        opened = [enemy for enemy in battle.enemy_units(actor.player_id)
                  if _present(enemy) and battle.unit_can_be_selected(enemy, actor=actor)[0]
                  and battle.distance_between_units(actor, enemy) == now + 1]
        return 18.0 + min(len(opened), 2) * 7.0 if opened else -1000.0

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

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            stat, ally = self._selection(battle, actor, payload)
        except ActionError:
            return -1000.0
        before = self._nearest_enemy_distance(battle, actor, ally.position)
        best = min(self._nearest_enemy_distance(battle, actor, cell)
                   for cell in self._landings(battle, actor, ally))
        attack_window = (best <= ally.stat("speed") + ally.targeting_range()
                         and before > ally.stat("speed") + ally.targeting_range())
        sacrifice = {"attack": 31, "defense": 31, "speed": 25,
                     "attack_range": 30, "mana": 18}[stat]
        benefit = 60 if attack_window else max(0, before - best) * 5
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
        return access - distance * 3

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            stat, ally = self._selection(battle, actor, payload)
        except ActionError:
            battle.log_public_event("召集目标或能力选择已失效。", source=actor)
            return
        checked = battle.validate_target(actor, ally, action_name=self.name,
                                         is_skill=True, is_hostile=False)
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
        try:
            battle.move_unit(ally, Position(x, y), via_skill=True, forced=True,
                             allow_anywhere=True, max_distance=max(battle.width, battle.height),
                             tags={self.code, "teleport"})
        except ActionError:
            battle.log_public_event("召集落格已失效。", source=actor, target=ally)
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

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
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
                         "本场一次；破魔；命中敌人后令其三个本人轮不能使用技能。",
                         max_uses_per_battle=1, target_mode="unit")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if target.magic_immunity or target.has_status("食人魔魔眼封技"):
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
                         "每3本人轮一次；破魔且追踪回避；命中后至目标下个本人轮结束前不能移动。",
                         cooldown_turns=3, target_mode="unit")

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {**super().queued_payload_metadata(battle, actor, payload), "cannot_evade": True}

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if target.magic_immunity or target.cannot_move or target.has_status("绊马索禁移"):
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
        cell = Position(actor.position.x + dx, actor.position.y + dy)
        if not battle.in_bounds(cell):
            raise ActionError("猛攻方向超出棋盘。")
        return cell

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = [Position(actor.position.x + dx, actor.position.y + dy)
                 for dx, dy in ALL_DIRECTIONS if actor.position is not None
                 and battle.in_bounds(Position(actor.position.x + dx, actor.position.y + dy))]
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "cell_direction", "directions": [
                    {"dx": dx, "dy": dy, "label": f"{dx:+d},{dy:+d}"}
                    for dx, dy in ALL_DIRECTIONS]}}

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
        if payload and payload.get("direction") is not None:
            try:
                self.aim(battle, actor, payload)
            except (ActionError, ValueError, TypeError) as exc:
                return False, str(exc)
        return True, ""

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y, "direction": {"dx": dx, "dy": dy}}
                for dx, dy in ALL_DIRECTIONS if actor.position is not None
                for cell in [Position(actor.position.x + dx, actor.position.y + dy)]
                if battle.in_bounds(cell)]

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
