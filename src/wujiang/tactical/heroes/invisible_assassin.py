"""R278 隐形刺客的区域压制、净魂、闪烁、潜伏与绝杀。"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import InvincibleUntilActionStatus, positions_to_dict
from wujiang.tactical.heroes.ai_candidate_plan import RANKED_CANDIDATES
from wujiang.tactical.heroes.mechanics.area_helpers import area_patterns_preview
from wujiang.tactical.heroes.mechanics.declared_area import DeclaredAreaSkillMixin
from wujiang.tactical.heroes.mechanics.directional_attack_area import queue_repeated_basic_attacks
from wujiang.tactical.heroes.mechanics.next_five_effects import apply_piercing_status_effect, remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


class AssassinSoulSlow(StatusEffect):
    """Lock the recipient's final speed at one for two of its own turns."""

    def __init__(self) -> None:
        super().__init__("净魂减速", "速变为1，持续2个本人回合。",
                         duration=2, tick_scope="owner_turn_end")

    def finalize_stat(self, stat_name: str, value: float) -> float:
        return 1.0 if stat_name == "speed" else value


class AssassinSoulEnemySkill(Skill):
    """Piercing hostile slowdown or complete friendly status purification."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("assassin_soul_cleanse", "净魂",
                         "费0.5魔、范4、无伤破魔；敌方速变1持续2轮，友方清除现有全部不利状态。",
                         mana_cost=0.5, target_mode="unit")

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 4

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if _present(unit) and battle.distance_between_units(actor, unit) <= 4
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        cells = [cell for unit in targets for cell in battle.unit_cells(unit)]
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": target.unit_id}
                for target in self.targets(battle, actor)
                if self.ai_payload_value(battle, actor, {"target_unit_id": target.unit_id}) > 0]

    def ai_empty_payload_filter_reason(self, context: Any,
                                       preview_patterns: list[Any]) -> str | None:
        del preview_patterns
        return ("no_profitable_soul_target"
                if not self.ai_payload_candidates(context.battle, context.actor, context.action)
                else None)

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        if target.player_id == actor.player_id:
            return 35.0 * sum(status.is_negative_for(battle, target)
                              for status in target.statuses) - 8.0
        if target.magic_immunity:
            return -1000.0
        speed_loss = max(0.0, target.stat("speed") - 1.0)
        shield_value = 20.0 if target.total_shields() else 0.0
        return speed_loss * 22.0 + shield_value - 12.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return (target is not None and target.player_id != actor.player_id
                and self.ai_payload_value(battle, actor, payload) > 0)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target not in self.targets(battle, actor):
            return
        if target.player_id == actor.player_id:
            hit = battle.validate_target(actor, target, action_name=self.name,
                                         is_skill=True, is_hostile=False,
                                         tags={"skill", self.code})
            if hit.cancelled:
                return
            recipient = hit.target
            removed = [status for status in list(recipient.statuses)
                       if status.is_negative_for(battle, recipient)]
            for status in removed:
                recipient.remove_status(status, battle)
            if removed:
                battle.record_skill_effect(recipient)
                battle.log_public_event(f"{recipient.name} 被净魂清除了 {len(removed)} 项不利状态。",
                                        source=actor, target=recipient)
            return
        if apply_piercing_status_effect(
                battle, actor, target, action_name=self.name,
                status=AssassinSoulSlow(), is_skill=True,
                tags={"skill", self.code}, cannot_evade=False):
            battle.log_public_event(f"{target.name} 被净魂减速至1。",
                                    source=actor, target=target)


class AssassinSmokeField(BattleFieldEffect):
    """A visible fixed area; skill legality and attack odds follow current occupancy."""

    def __init__(self, source_player_id: int, cells: list[Position], expires_round: int,
                 source_unit_id: str | None = None) -> None:
        super().__init__("刺客烟雾", "敌人在区域内不能使用主动技能，普攻有1/2概率落空。")
        self.source_player_id = source_player_id
        if source_unit_id is not None:
            self.source_unit_id = source_unit_id
        self.cells = list(cells)
        self.expires_round = expires_round
        # Each entry has one independently chainable impact. Until it resolves,
        # the entering unit may still react; a resisted impact lasts until exit.
        self.unaffected_entries: set[str] = set()
        self.entry_serials: dict[str, int] = {}

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells)

    def board_marker(self, battle: Battle) -> str:
        return "烟"

    def contains_enemy(self, battle: Battle, actor: Unit) -> bool:
        return (_present(actor) and actor.player_id != self.source_player_id
                and actor.unit_id not in self.unaffected_entries
                and not actor.magic_immunity and not actor.skill_non_damage_effects_blocked()
                and not actor.direct_effects_blocked()
                and bool(set(self.cells).intersection(battle.unit_cells(actor))))

    def _in_area(self, battle: Battle, unit: Unit) -> bool:
        return _present(unit) and bool(set(self.cells).intersection(battle.unit_cells(unit)))

    def _queue_entry(self, battle: Battle, unit: Unit) -> None:
        source_unit_id = getattr(self, "source_unit_id", None)
        if (source_unit_id is None or self not in battle.field_effects
                or unit.player_id == self.source_player_id or not self._in_area(battle, unit)
                or unit.unit_id in self.unaffected_entries):
            return
        source = battle.units.get(source_unit_id)
        if source is None:
            source = next((old for old in battle.destroyed_units
                           if old.unit_id == source_unit_id), None)
        if source is None:
            return
        self.unaffected_entries.add(unit.unit_id)
        serial = self.entry_serials.get(unit.unit_id, 0) + 1
        self.entry_serials[unit.unit_id] = serial
        battle.queue_skill_effect_action(
            actor=source, display_name="烟雾入区", effect_code="invisible_smoke_entry",
            payload={"target_unit_id": unit.unit_id, "entry_serial": serial,
                     "ignore_shield": True,
                     "origin_skill_code": "invisible_smoke",
                     "after_death_effect": not source.alive},
            target_units=[unit], target_cells=battle.unit_cells(unit),
            include_cell_units=False, effect_resolver=self._resolve_entry,
        )

    def _resolve_entry(self, battle: Battle, source: Unit, action: Any) -> None:
        if self not in battle.field_effects:
            return
        target = battle.units.get(str(action.payload.get("target_unit_id") or ""))
        if (target is None or not self._in_area(battle, target)
                or action.payload.get("entry_serial") != self.entry_serials.get(target.unit_id)):
            return
        if target.direct_effects_blocked():
            return
        result = battle.validate_target(
            source, target, action_name="烟雾", is_skill=True, is_hostile=True,
            ignore_shield=True, ignore_targeting_restrictions=True,
            resolve_defenses=False,
            tags={"skill", "invisible_smoke", "field_entry"},
        )
        if result.cancelled:
            if result.reason:
                battle.log_public_event(result.reason, source=source, target=target)
            return
        if target.total_shields() > 0:
            target.consume_one_shield()
            battle.log_public_event(f"{target.name} 的 1 层护盾被【烟雾】贯穿并打碎。",
                                    source=source, target=target)
        if target.dodge_charges > 0 and not result.cannot_evade:
            target.dodge_charges -= 1
            battle.log_public_event(f"{target.name} 闪避了【烟雾】。", source=source, target=target)
            return
        if battle.destroy_clone_for_skill_effect(target, source=source, action_name="烟雾"):
            return
        battle.record_skill_effect(target)
        self.unaffected_entries.discard(target.unit_id)
        battle.log_public_event(f"{target.name} 受到烟雾影响。", source=source, target=target)

    def on_unit_entered(self, battle: Battle, unit: Unit) -> None:
        self._queue_entry(battle, unit)

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        if ctx.unit.player_id == self.source_player_id:
            return
        was_inside = bool(set(self.cells).intersection(battle.unit_cells_at(ctx.unit, ctx.start)))
        is_inside = self._in_area(battle, ctx.unit)
        if was_inside and not is_inside:
            self.unaffected_entries.discard(ctx.unit.unit_id)
            self.entry_serials[ctx.unit.unit_id] = self.entry_serials.get(ctx.unit.unit_id, 0) + 1
        elif is_inside and not was_inside:
            self._queue_entry(battle, ctx.unit)

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if self.contains_enemy(battle, actor) and skill.timing == "active":
            return True, "处于烟雾中，不能使用主动技能。"
        return False, ""

    def ai_requires_skill_candidate_legality(self, battle: Battle, actor: Unit,
                                             skill: Skill) -> bool:
        return self.contains_enemy(battle, actor) and skill.timing == "active"

    def before_basic_attack_resolution(self, battle: Battle, actor: Unit,
                                       payload: dict[str, Any]) -> bool:
        if not self.contains_enemy(battle, actor):
            return True
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return True
        if "assassin_smoke_attack_hit" not in payload:
            payload["assassin_smoke_attack_hit"] = battle.roll_chance(
                0.5, action_name="烟雾普攻命中判定", beneficiary_player_id=actor.player_id)
            battle.log_public_event(
                f"{actor.name} 的烟雾普攻判定：{'命中' if payload['assassin_smoke_attack_hit'] else '落空'}。",
                source=actor)
        if not payload["assassin_smoke_attack_hit"]:
            payload["basic_attack_failed_reason"] = "烟雾"
        return bool(payload["assassin_smoke_attack_hit"])

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ((direct_scoring() or getattr(battle, "_ai_probe_active", False))
                and ctx.source is not None and not ctx.is_skill and "attack" in ctx.tags
                and self.contains_enemy(battle, ctx.source)
                and "assassin_smoke_expected" not in ctx.modifier_receipts):
            ctx.complete_block_chance = 1.0 - (1.0 - ctx.complete_block_chance) * 0.5
            ctx.complete_block_label = "烟雾普攻命中判定"
            ctx.modifier_receipts.add("assassin_smoke_expected")

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if battle.round_number >= self.expires_round:
            battle.remove_field_effect(self)


class AssassinSmokeSkill(DeclaredAreaSkillMixin, Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_candidate_plan = RANKED_CANDIDATES
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("invisible_smoke", "烟雾",
                         "每2轮一次；范2选3×3，区域内敌人不能使用主动技能，普攻有1/2概率落空；破魔；持续2轮。",
                         cooldown_turns=2, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 3, 3, attack_range=2)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        # The field owns each recipient's impact after the geometry is declared.
        return []

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        field = AssassinSmokeField(actor.player_id, cells, battle.round_number + 2,
                                   source_unit_id=actor.unit_id)
        battle.add_field_effect(field, source=actor)
        for unit in battle.effect_units_at_cells(cells):
            field.on_unit_entered(battle, unit)
        battle.log_public_event(f"{actor.name} 制造了持续2轮的烟雾。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = set(self.chosen_cells(battle, actor, payload))
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = 0.0
        for unit in battle.all_units():
            if not _present(unit) or not battle.unit_can_be_selected(unit, actor=actor)[0]:
                continue
            if not cells.intersection(battle.unit_cells(unit)):
                continue
            active_count = sum(skill.timing == "active" and skill.cooldown_remaining == 0
                               for skill in unit.skills)
            pressure = (0.0 if unit.cannot_attack else 17.0) + min(3, active_count) * 12.0
            value += pressure if unit.player_id != actor.player_id else -pressure * 0.25
        return value - 8.0

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class UnusedAttackStealth(Trait):
    """Only an owner turn without any basic attack grants ordinary stealth."""

    def __init__(self) -> None:
        super().__init__("潜伏", "本人进攻回合没有普攻时，回合结束获得隐身。")
        self.attacked_this_turn = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.attacked_this_turn = False

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        if actor is self.owner:
            self.attacked_this_turn = True

    def on_owner_turn_end(self, battle: Battle) -> None:
        actor = self.owner
        if (_present(actor) and not self.attacked_this_turn and actor.attacks_used == 0
                and not actor.has_status("隐身")):
            actor.add_status(InvincibleUntilActionStatus(), source=actor)
            battle.log_public_event(f"{actor.name} 本轮未攻击，进入隐身。", source=actor, target=actor)


class BlinkAssaultSkill(Skill):
    """Choose a unit and a legal adjacent landing, then queue two basic hits."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    is_displacement_skill = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("invisible_blink_assault", "闪烁突袭",
                         "每本人轮一次；瞬移到11×11内所选单位周围，若为敌人则逐次普攻两次。",
                         max_uses_per_turn=1, target_mode="unit")

    def candidates(self, battle: Battle, actor: Unit) -> list[tuple[Unit, list[Position]]]:
        if not _present(actor) or actor.cannot_move:
            return []
        result = []
        for target in battle.all_units():
            if (target is actor or not _present(target)
                    or battle.distance_between_units(actor, target) > 5
                    or not battle.unit_can_be_selected(target, actor=actor)[0]):
                continue
            body = set(battle.unit_cells(target))
            cells = [cell for cell in square_around_cells(battle, body, 1)
                     if cell not in body and cell != actor.position
                     and battle.can_place_unit(actor, cell, mover=actor)]
            if cells:
                result.append((target, cells))
        return result

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Unit, Position] | None:
        try:
            target_id = str(payload["target_unit_id"])
            landing = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError):
            return None
        return next(((target, landing) for target, cells in self.candidates(battle, actor)
                     if target.unit_id == target_id and landing in cells), None)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.cannot_move:
            return False, "当前不能位移。"
        if not self.candidates(battle, actor):
            return False, "11×11内没有单位周围的合法落格。"
        if payload and any(key in payload for key in ("target_unit_id", "x", "y")):
            if self.selected(battle, actor, payload) is None:
                return False, "请选择单位及其周围的合法落格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        candidates = self.candidates(battle, actor)
        return {"cells": positions_to_dict(cell for _, cells in candidates for cell in cells),
                "target_unit_ids": [target.unit_id for target, _ in candidates],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_cell", "target_key": "target_unit_id",
                              "candidates": [{"id": target.unit_id, "cells": positions_to_dict(cells)}
                                             for target, cells in candidates]}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        selected = self.selected(battle, actor, payload)
        return [selected[1]] if selected is not None else []

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        selected = self.selected(battle, actor, payload)
        return [selected[0]] if selected is not None else []

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        selected = self.selected(battle, actor, payload)
        if selected is None:
            battle.log_public_event(f"{actor.name} 的闪烁突袭落格已失效。", source=actor)
            return
        target, landing = selected
        battle.move_unit(actor, landing, via_skill=True, allow_anywhere=True,
                         tags={"invisible_blink_assault"})
        if actor.position != landing or target.player_id == actor.player_id or not _present(target):
            return
        cell = next((cell for cell in battle.unit_cells(target)
                     if battle.attack_target_allowed(actor, target, payload={
                         "type": "attack", "unit_id": actor.unit_id,
                         "target_unit_id": target.unit_id, "x": cell.x, "y": cell.y,
                         "reaction_attack": True})[0]), None)
        if cell is not None:
            queue_repeated_basic_attacks(battle, actor, cells=[cell], count=2,
                                         name="闪烁突袭", code=self.code)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "x": cell.x, "y": cell.y}
                for target, cells in self.candidates(battle, actor) for cell in cells]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        selected = self.selected(battle, actor, payload)
        if selected is None:
            return -1000.0
        target, landing = selected
        if target.player_id == actor.player_id:
            nearest = min((landing.distance_to(enemy.position) for enemy in battle.enemy_units(actor.player_id)
                           if _present(enemy)), default=8)
            return 13.0 - 3.0 * nearest
        if target.physical_immunity:
            return -20.0
        damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
        hit_value = 2 * min(target.current_hp, damage) * 80.0
        if target.total_shields() > 0:
            hit_value = max(14.0, hit_value * 0.5)
        return hit_value + 18.0 - 3.0 * landing.distance_to(actor.position)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        selected = self.selected(battle, actor, payload)
        return (selected is not None and selected[0].player_id != actor.player_id
                and self.ai_payload_value(battle, actor, payload) > 0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


def _resolve_assassin_ultimate_pulse(battle: Battle, actor: Unit, queued: Any) -> None:
    field = next((effect for effect in battle.field_effects
                  if isinstance(effect, AssassinUltimateField)
                  and effect.owner_unit_id == actor.unit_id), None)
    if field is None or not actor.alive or not actor.banished:
        return
    cells = set(field.cells(battle))
    contexts = []
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if not _present(target) or not cells.intersection(battle.unit_cells(target)):
            continue
        ctx = battle.resolve_attack_damage(
            actor, target, action_name=queued.display_name,
            tags={"attack", "area_attack", "invisible_ultimate"},
            payload={"queued_resolution": True, "reaction_attack": True,
                     "attack_cost": 0, "attack_cells": positions_to_dict(cells),
                     "area_attack": True, "single_hit_per_recipient": True,
                     "target_unit_id": target.unit_id},
        )
        if ctx is not None:
            contexts.append(ctx)
    actor.notify_basic_attack_finished(battle, queued.payload, contexts, missed=not contexts)
    if queued.payload.get("assassin_ultimate_pulse") == 1:
        field.queue_pulse(battle, actor, 2)
    else:
        field.owner_turns_attacked += 1


class AssassinUltimateField(BattleFieldEffect):
    """Fixed origin and two independently chainable attack pulses each owner turn."""

    ai_optional_choice_owned = True
    requires_turn_end_choice = True

    def __init__(self, actor: Unit, origin: Position) -> None:
        super().__init__("绝杀秘技位面", "原格固定7×7，两本人进攻回合各攻击两次，期间不能被选中。")
        self.owner_unit_id = actor.unit_id
        self.player_id = actor.player_id
        self.origin = origin
        self.owner_turns_attacked = 0

    def cells(self, battle: Battle) -> list[Position]:
        return [Position(x, y) for x in range(self.origin.x - 3, self.origin.x + 4)
                for y in range(self.origin.y - 3, self.origin.y + 4)
                if battle.in_bounds(Position(x, y))]

    def affected_cells(self, battle: Battle) -> list[Position]:
        return self.cells(battle)

    def board_marker(self, battle: Battle) -> str:
        return "影"

    def permits_banished_source_action(self, battle: Battle, actor: Unit,
                                       queued_action: Any) -> bool:
        return (actor.unit_id == self.owner_unit_id
                and queued_action.payload.get("effect_code") == "invisible_ultimate_pulse")

    def queue_pulse(self, battle: Battle, actor: Unit, index: int) -> None:
        cells = self.cells(battle)
        targets = [unit for unit in battle.effect_units_at_cells(cells) if unit is not actor]
        battle.queue_skill_effect_action(
            actor=actor, display_name=f"绝杀秘技第{index}击",
            effect_code="invisible_ultimate_pulse",
            payload={"assassin_ultimate_pulse": index,
                     "attack_cells": positions_to_dict(cells),
                     "origin_action_type": "attack", "attack_cost": 0,
                     "from_field_effect": True},
            target_units=targets, target_cells=cells, include_cell_units=False,
            hostile=any(unit.player_id != actor.player_id for unit in targets),
            effect_resolver=_resolve_assassin_ultimate_pulse,
            segment_index=index, segment_count=2,
        )

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if (active_unit is None or active_unit.unit_id != self.owner_unit_id
                or self.owner_turns_attacked >= 2):
            return
        owner = battle.units.get(self.owner_unit_id)
        if owner is not None and owner.alive and owner.banished:
            self.queue_pulse(battle, owner, 1)

    def return_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        surrounding = [Position(x, y)
                       for x in range(self.origin.x - 1, self.origin.x + 2)
                       for y in range(self.origin.y - 1, self.origin.y + 2)
                       if (x, y) != (self.origin.x, self.origin.y)]
        return [cell for cell in surrounding
                if battle.can_place_unit(actor, cell, mover=actor)]

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        actor = battle.units.get(self.owner_unit_id)
        if actor is None or not actor.alive:
            battle.remove_field_effect(self)
            return
        if (ended_player_id != self.player_id
                or battle.current_turn_slot_unit_id() != self.owner_unit_id
                or self.owner_turns_attacked < 2):
            return
        if battle.can_place_unit(actor, self.origin, mover=actor):
            battle.restore_banished_unit(actor, self.origin)
            battle.remove_field_effect(self)
            return
        cells = self.return_cells(battle, actor)
        options = [f"{cell.x},{cell.y}" for cell in cells]
        if not options:
            battle.log_public_event(f"{actor.name} 原格及周围暂无合法回场格。", source=actor)
            return
        choice = battle.optional_position_choice(
            actor, options, action_name="绝杀秘技：选择原格周围回场格",
            kind="required_placement",
            choice_context={"assassin_ultimate_return": actor.unit_id,
                            "source_unit_id": actor.unit_id,
                            "placement_cells": positions_to_dict(cells)},
        )
        if choice not in options:
            return
        cell = cells[options.index(choice)]
        if battle.can_place_unit(actor, cell, mover=actor):
            battle.restore_banished_unit(actor, cell)
            battle.remove_field_effect(self)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("choice_context") or {}).get("assassin_ultimate_return") != self.owner_unit_id:
            return None
        try:
            x, y = (int(piece) for piece in choice.split(",", 1))
        except (AttributeError, TypeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        threats = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if _present(enemy) and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        return -sum(20.0 for enemy in threats
                    if battle.unit_distance_to_cell(enemy, cell) <= enemy.targeting_range())


class AssassinUltimateSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_owned_reaction_only = True
    reacts_to_enemy_move = True
    reacts_to_unaffected_enemy_skill = True
    reacts_to_enemy_passive_reaction = True

    def __init__(self) -> None:
        super().__init__("invisible_ultimate", "绝杀秘技",
                         "随时使用；每4本人轮一次，消失2本人轮；原格固定7×7每本人进攻轮攻击两次，结束原格优先回场。",
                         cooldown_turns=4, timing="instant", target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if any(isinstance(effect, AssassinUltimateField)
               and effect.owner_unit_id == actor.unit_id for effect in battle.field_effects):
            return False, "绝杀秘技仍在持续。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            return
        origin = actor.position
        battle.banish_unit(actor, 999)
        if not actor.banished:
            return
        battle.add_field_effect(AssassinUltimateField(actor, origin))
        battle.log_public_event(f"{actor.name} 从原位面消失，绝杀秘技锁定原格 ({origin.x},{origin.y})。",
                                source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_reaction_payloads(self, battle: Battle, actor: Unit,
                             queued_action: Any, option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id,
                 "action_code": self.code}]

    def ai_reaction_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_reaction_payloads(context.battle, context.actor,
                                         context.queued_action, context.option)

    def ai_lightweight_reaction_score(self, battle: Battle, actor: Unit,
                                      queued_action: Any, payload: dict[str, Any]) -> float:
        threatened = (actor.unit_id in queued_action.target_unit_ids
                      or bool(set(battle.unit_cells(actor)).intersection(queued_action.target_cells)))
        return self.ai_payload_value(battle, actor, payload) + (100.0 if threatened else 0.0)

    def ai_reaction_score(self, context: Any) -> float:
        return self.ai_lightweight_reaction_score(context.battle, context.actor,
                                                  context.queued_action, context.payload)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.position is None:
            return -1000.0
        cells = set(AssassinUltimateField(actor, actor.position).cells(battle))
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                   and cells.intersection(battle.unit_cells(unit))]
        allies = [unit for unit in battle.player_units(actor.player_id)
                  if unit is not actor and _present(unit)
                  and cells.intersection(battle.unit_cells(unit))]
        attack_value = sum(max(0.25, battle.damage_rule.calculate_damage(
            actor.stat("attack"), unit.stat("defense"))) * 70.0 for unit in enemies)
        ally_cost = sum(max(0.25, battle.damage_rule.calculate_damage(
            actor.stat("attack"), unit.stat("defense"))) * 70.0 for unit in allies)
        threatened = sum(battle.distance_between_units(actor, unit) <= unit.targeting_range()
                         for unit in battle.enemy_units(actor.player_id) if _present(unit))
        return attack_value * 2.0 - ally_cost * 2.0 + threatened * 30.0 - 20.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)
