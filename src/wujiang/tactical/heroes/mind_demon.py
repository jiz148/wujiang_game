"""R152 精神力恶魔: variable frontal suppression and its follow-up powers."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect,
    Trait, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.frost_dragon import _front_cells
from wujiang.tactical.heroes.mechanics.kaiser import CannotActNextTurnStatus


_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))
_DIR_LABELS = {(1, 0): "右", (-1, 0): "左", (0, 1): "下", (0, -1): "上"}


def _present(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


class NineManaLimitTrait(Trait):
    def __init__(self) -> None:
        super().__init__("魔上限9", "本人的魔能力上限至少为9。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(value, 9.0) if stat_name == "mana" else value


class MindSuppressionStatus(CannotActNextTurnStatus):
    def __init__(self, applied_turn_number: int) -> None:
        super().__init__("精神压制", applied_turn_number)
        self.description = "直到本人下个进攻回合结束前不能行动。"
        self.is_skill_effect = True


class MindSuppressSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self, *, instant: bool = False) -> None:
        super().__init__("mind_suppress_instant" if instant else "mind_suppress",
                         "压制（随时）" if instant else "压制",
                         "费1–9魔，身前对应1×1–9×9无伤破魔压制；不可回避、无视魔免；受体下个本人进攻回合结束解除。",
                         mana_cost=1, target_mode="cell",
                         timing="instant" if instant else "active")

    def patterns(self, battle: Battle, actor: Unit, size: int) -> list[list[Position]]:
        return [cells for direction in _DIRECTIONS
                if (cells := _front_cells(battle, actor, direction, depth=size, width=size))]

    def choices(self, battle: Battle, actor: Unit) -> list[dict[str, Any]]:
        return [{"code": str(size), "label": f"{size}魔 · {size}×{size}",
                 "patterns": [positions_to_dict(cells) for cells in self.patterns(battle, actor, size)]}
                for size in range(1, 10) if self.mana_payer(battle, actor).can_pay_mana(
                    self.mana_cost_for_payload(battle, actor, {"choice_code": str(size)}))]

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        raw = (payload or {}).get("choice_code")
        return float(int(raw)) if str(raw).isdigit() and 1 <= int(raw) <= 9 else 1.0

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        raw = str(payload.get("choice_code") or "")
        if not raw.isdigit() or not 1 <= int(raw) <= 9:
            raise ActionError("压制需要选择1至9魔的范围。")
        size = int(raw)
        chosen = battle.payload_positions(payload, "cells")
        key = {(cell.x, cell.y) for cell in chosen}
        for pattern in self.patterns(battle, actor, size):
            if key and key == {(cell.x, cell.y) for cell in pattern}:
                return pattern
        raise ActionError("压制选择的区域不属于该档身前范围。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.choices(battle, actor):
            return False, "魔不足或没有可选的身前区域。"
        if payload and ("choice_code" in payload or "cells" in payload):
            try:
                self.selected_cells(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.choices(battle, actor)
        return {"cells": [cell for choice in choices for pattern in choice["patterns"]
                          for cell in pattern], "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "choice_pattern", "ordered": False,
                              "choice_prompt": "选花费与身前区域；每1魔对应增加一格长宽。",
                              "choices": choices}}

    def reaction_preview(self, battle: Battle, actor: Unit,
                         queued_action: QueuedAction) -> dict[str, Any]:
        return self.preview(battle, actor)

    def can_react_with_payload(self, battle: Battle, actor: Unit,
                               queued_action: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued_action, payload)
        if not ok:
            return ok, reason
        try:
            self.selected_cells(battle, actor, payload or {})
        except ActionError as exc:
            return False, str(exc)
        return True, ""

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.selected_cells(battle, actor, payload), ignore=actor)

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = []
        for choice in self.choices(battle, actor):
            for cells in choice["patterns"]:
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": self.code, "choice_code": choice["code"],
                           "cells": cells}
                ranked.append((self.ai_payload_value(battle, actor, payload), payload))
        ranked.sort(key=lambda item: item[0], reverse=True)
        # The AI scorer rejects unprofitable areas. Still return legal geometry
        # so a distant enemy is not reported as a payload-generation failure.
        return [payload for _, payload in ranked[:12]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{**payload, "type": "chain_react", "action_code": self.code}
                for payload in self.ai_payload_candidates(battle, actor, option)]

    def ai_lightweight_reaction_candidates(
        self, battle: Battle, actor: Unit, queued_action: QueuedAction,
    ) -> list[tuple[float, dict[str, Any]]]:
        return [(self.ai_payload_value(battle, actor, payload), payload)
                for payload in self.ai_reaction_payloads(battle, actor, queued_action, {})]

    def ai_reaction_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_cells(battle, actor, payload)
        except (ActionError, ValueError, TypeError):
            return -1000.0
        score = -12.0 * self.mana_cost_for_payload(battle, actor, payload)
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.direct_effects_blocked():
                continue
            value = 80.0 if not target.has_status("精神压制") else 10.0
            score += value if target.player_id != actor.player_id else -value * 1.5
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets=None,
                                  shared=None, action=None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        declaration = (battle.resolving_action if battle.is_declared_resolution(actor, payload, {"skill"})
                       else None)
        cells = declaration.target_cells if declaration is not None else self.selected_cells(battle, actor, payload)
        targets = battle.effect_units_at_cells(cells, ignore=actor)
        if declaration is not None:
            declared_ids = set(declaration.target_unit_ids)
            targets = [target for target in targets if target.unit_id in declared_ids]
        battle.queue_skill_effect_action(
            actor=actor, display_name=self.name, effect_code="mind_suppress_effect",
            target_units=targets,
            target_cells=cells, include_cell_units=False,
            payload={"cells": positions_to_dict(cells)}, effect_resolver=self._resolve)

    def _resolve(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        for unit_id in queued.target_unit_ids:
            target = battle.units.get(unit_id)
            if target is None or not _present(target) or not set(
                    battle.unit_cells(target)).intersection(queued.target_cells):
                continue
            target = battle.effect_recipient(target)
            if target.direct_effects_blocked():
                continue
            checked = battle.validate_target(
                actor, target, action_name=self.name, is_skill=True,
                is_hostile=target.player_id != actor.player_id, ignore_shield=True,
                ignore_magic_immunity=True, cannot_evade=True,
                resolve_defenses=False, tags={"skill", self.code})
            if checked.cancelled:
                continue
            if target.player_id != actor.player_id and target.total_shields() > 0:
                target.consume_one_shield()
            if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=self.name):
                continue
            target.add_status(MindSuppressionStatus(battle.turn_number), source=actor)
            battle.record_skill_effect(target)
            battle.log_public_event(f"{target.name} 被压制，下个本人进攻回合结束前不能行动。",
                                    source=actor, target=target)


class MentalBurstSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("mental_burst", "精神爆裂", "每2轮一次；全场正被压制的单位各受到按攻4结算的伤害。",
                         cooldown_turns=2, target_mode="self")

    def targets(self, battle: Battle) -> list[Unit]:
        return [unit for unit in battle.effect_units(battle.all_units()) if _present(unit)
                and unit.has_status("精神压制")]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle)
        return {"cells": positions_to_dict([cell for target in targets
                                             for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets(battle)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        value = 0.0
        for target in self.targets(battle):
            if target.magic_immunity or target.total_shields() > 0:
                continue
            amount = battle.damage_rule.calculate_damage(4, target.stat("defense"))
            damage = min(target.current_hp, target.damage_fraction_after_limits(amount))
            value += damage * (90.0 if target.player_id != actor.player_id else -135.0)
        return value

    def directly_damages_on_use(self) -> bool:
        return True

    def ai_attack_power(self, battle, actor, payload, target, cells) -> float:
        return 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.targets(battle)
        battle.queue_skill_effect_action(
            actor=actor, display_name=self.name, effect_code="mental_burst_effect",
            target_units=targets,
            target_cells=[cell for target in targets for cell in battle.unit_cells(target)],
            include_cell_units=False, payload={"attack_power": 4}, effect_resolver=self._resolve)

    def _resolve(self, battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        for unit_id in queued.target_unit_ids:
            target = battle.units.get(unit_id)
            if target is None or not _present(target) or not target.has_status("精神压制"):
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=4,
                is_skill=True, action_name=self.name, tags={"skill", self.code}))


class MentalDriveSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("mental_drive", "精神脑魔", "每2轮一次；无伤破魔，选本人范内单位及方向尽量直推3格，可选自己。",
                         cooldown_turns=2, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if _present(unit)
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def _choice(self, battle: Battle, actor: Unit,
                payload: dict[str, Any]) -> tuple[Unit, tuple[int, int]]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        raw = payload.get("direction") or {}
        direction = (raw.get("dx"), raw.get("dy")) if isinstance(raw, dict) else ()
        if target not in self.targets(battle, actor) or direction not in _DIRECTIONS:
            raise ActionError("精神脑魔须选择范内单位与正交推动方向。")
        return target, direction

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "当前范内没有可选择的单位。"
        if payload and ("target_unit_id" in payload or "direction" in payload):
            try:
                self._choice(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets
                                             for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_direction", "directions": [
                    {"dx": dx, "dy": dy, "label": _DIR_LABELS[(dx, dy)]}
                    for dx, dy in _DIRECTIONS]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [self._choice(battle, actor, payload)[0]]

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id,
                 "direction": {"dx": dx, "dy": dy}}
                for target in self.targets(battle, actor) for dx, dy in _DIRECTIONS]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target, direction = self._choice(battle, actor, payload)
        except ActionError:
            return -1000.0
        if target.position is None or target.skill_non_damage_effects_blocked():
            return -1000.0
        cell = target.position.offset(*direction)
        if not battle.can_place_unit(target, cell, ignore=target, mover=target):
            return -1000.0
        before = battle.distance_between_units(actor, target)
        after = battle.unit_distance_to_cell(actor, cell)
        return (30.0 + (before - after) * 15.0
                if target.player_id == actor.player_id else 24.0 + (after - before) * 18.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target, direction = self._choice(battle, actor, payload)
        checked = battle.validate_target(
            actor, target, action_name=self.name, is_skill=True,
            is_hostile=target.player_id != actor.player_id, ignore_shield=True,
            resolve_defenses=False, tags={"skill", self.code})
        if checked.cancelled:
            return
        target = checked.target
        if target.player_id != actor.player_id and target.total_shields() > 0:
            target.consume_one_shield()
        for _ in range(3):
            if not _present(target) or target.cannot_move:
                break
            assert target.position is not None
            destination = target.position.offset(*direction)
            if not battle.can_place_unit(target, destination, ignore=target, mover=target):
                break
            battle.move_unit(target, destination, via_skill=True, forced=True,
                             max_distance=1, tags={self.code})


class HyperPerceptionStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("超感知", "压制也能随时发动；持续本人3轮。",
                         duration=3, tick_scope="owner_turn_end")
        self.instant_skill = MindSuppressSkill(instant=True)

    def bind(self, owner: Unit) -> "HyperPerceptionStatus":
        super().bind(owner)
        self.instant_skill.bind(owner)
        return self

    def provided_components(self) -> tuple[Skill, ...]:
        return (self.instant_skill,)


class HyperPerceptionSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hyper_perception", "超感知", "大招；持续本人3轮，压制可以随时使用。",
                         target_mode="self", max_uses_per_battle=1)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.has_status("超感知") or actor.current_mana < 1:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        return 36.0 + min(4, len(enemies)) * 8.0 if enemies else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(HyperPerceptionStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 开启超感知，压制可随时使用。", source=actor)
