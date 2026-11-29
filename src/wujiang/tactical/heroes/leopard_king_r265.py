"""R265 source-confirmed speed toggle and near/far damage guard."""

from __future__ import annotations

from copy import copy, deepcopy
from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.base import build_unit_id
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.clone_split import maybe_swap_new_clones


class LeopardHighSpeedStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("高速移动", speed_delta=3, range_delta=-1,
                         description="开启时速+3、范-1。")


class LeopardHighSpeedSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("leopard_high_speed", "高速移动",
                         "开关技能：每本人回合一次，只能在回合开始使用；开启时速+3、范-1。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.moved_this_turn or actor.attacks_used:
            return False, "高速移动只能在本人回合开始时切换。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.is_clone and actor.clone_dissolves_from_skill_effect():
            return -1000.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if enemy.alive and enemy.position is not None and not enemy.banished
                   and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        if not enemies:
            return -1000.0
        nearest = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        if actor.has_status("高速移动"):
            return 24.0 if nearest <= 2 and nearest > actor.targeting_range() else -1000.0
        old_reach = actor.targeting_range() + actor.normal_move_distance()
        new_reach = max(1, actor.targeting_range() - 1) + actor.normal_move_distance() + 3
        return 16.0 + min(3, nearest - old_reach) * 8.0 if old_reach < nearest <= new_reach else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        status = actor.get_status("高速移动")
        if status is None:
            actor.add_status(LeopardHighSpeedStatus(), source=actor)
            battle.log_public_event(f"{actor.name} 开启高速移动，速+3、范-1。", source=actor)
        else:
            actor.remove_status(status, battle)
            battle.log_public_event(f"{actor.name} 关闭高速移动，速与范恢复。", source=actor)


class LeopardLotusGrowthStatus(StatModifierStatus):
    """The lotus's permanent stat exchange, independent of a later return."""

    def __init__(self) -> None:
        super().__init__("王者的莲坐", attack_delta=1, defense_delta=2, speed_delta=-3,
                         description="攻+1、守+2、速-3；无持续轮数。")


class LeopardLotusSkill(Skill):
    """Exchange stats and optionally reclaim a destroyed leopard hero."""

    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("leopard_lotus", "王者的莲坐",
                         "本场一次；自身攻+1、守+2、速-3；有已毁豹头人时还可召回一名。",
                         max_uses_per_battle=1, target_mode="cell")

    @staticmethod
    def return_candidates(battle: Battle) -> list[Unit]:
        return [unit for unit in battle.destroyed_units
                if unit.unit_id not in battle.units and not unit.alive
                and "豹头人" in unit.name]

    def legal_landings(self, battle: Battle, actor: Unit, unit: Unit) -> list[Position]:
        if actor.position is None:
            return []
        projected = copy(unit)
        projected.player_id = actor.player_id
        if projected.is_summon:
            projected.summoner_id = actor.unit_id
            projected.preserved_turn_slot_id = None
        if not battle.unit_entry_allowed(projected)[0]:
            return []
        adjacent = {cell for own in battle.unit_cells(actor) for cell in battle.neighbors(own)}
        return sorted((cell for cell in adjacent
                       if battle.can_place_unit(projected, cell, ignore=unit)),
                      key=lambda cell: (cell.y, cell.x))

    def return_options(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Position]]:
        return [(unit, cell) for unit in self.return_candidates(battle)
                for cell in self.legal_landings(battle, actor, unit)]

    def selected_return(self, battle: Battle, actor: Unit,
                        payload: dict[str, Any]) -> tuple[Unit, Position] | None:
        options = self.return_options(battle, actor)
        if not options:
            return None
        unit_id = str(payload.get("revive_unit_id") or "")
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("请选择豹头人及其周围合法落格。") from exc
        for unit, candidate_cell in options:
            if unit.unit_id == unit_id and candidate_cell == cell:
                return unit, cell
        raise ActionError("豹头人或召回落格已经失效。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and self.return_options(battle, actor):
            try:
                self.selected_return(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        options = self.return_options(battle, actor)
        if not options:
            return {"cells": positions_to_dict(battle.unit_cells(actor)),
                    "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                    "requires_target": False}
        candidates = [{"id": unit.unit_id, "name": unit.name,
                       "cells": positions_to_dict(self.legal_landings(battle, actor, unit))}
                      for unit in self.return_candidates(battle)
                      if self.legal_landings(battle, actor, unit)]
        return {"cells": positions_to_dict(cell for _, cell in options),
                "target_unit_ids": [], "secondary_cells": positions_to_dict(battle.unit_cells(actor)),
                "requires_target": True,
                "selection": {"mode": "revive_unit_cell", "candidates": candidates}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        base = {"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}
        options = self.return_options(battle, actor)
        return [{**base, "revive_unit_id": unit.unit_id, "x": cell.x, "y": cell.y}
                for unit, cell in options] if options else [base]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.is_clone and actor.clone_dissolves_from_skill_effect():
            return -1000.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if enemy.alive and enemy.position is not None and not enemy.banished
                   and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        nearest = min((battle.distance_between_units(actor, enemy) for enemy in enemies), default=99)
        speed_loss = min(3.0, max(0.0, actor.stat("speed") - 1))
        defensive_need = 25.0 if actor.current_hp <= 0.5 else 0.0
        immediate_combat = 16.0 if nearest <= actor.targeting_range() + 1 else 0.0
        base = 19.0 + defensive_need + immediate_combat - speed_loss * 12.0
        if self.return_options(battle, actor):
            try:
                unit, cell = self.selected_return(battle, actor, payload) or (None, None)
            except ActionError:
                return -1000.0
            if unit is None or cell is None:
                return -1000.0
            threat = sum(1 for enemy in enemies if battle.unit_distance_to_cell(enemy, cell)
                         <= enemy.targeting_range())
            return base + 90.0 + unit.level * 15.0 + unit.stat("attack") * 5.0 - threat * 12.0
        return base

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        selected = self.selected_return(battle, actor, payload)
        actor.add_status(LeopardLotusGrowthStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 使用王者的莲坐，攻+1、守+2、速-3。",
                                source=actor, target=actor)
        if selected is None:
            return
        unit, cell = selected
        if cell not in self.legal_landings(battle, actor, unit):
            battle.log_public_event(f"{unit.name} 的召回格已被占用。", source=actor, target=unit)
            return
        for status in list(unit.statuses):
            if status.duration is not None:
                unit.remove_status(status, battle)
        battle.transfer_unit_control(unit, actor)
        if unit.is_summon:
            unit.summoner_id = actor.unit_id
            unit.preserved_turn_slot_id = None
        unit.alive = True
        unit.banished = False
        unit.current_hp = unit.max_health
        unit.current_mana = unit.max_mana()
        unit.turn_ready = False
        unit.can_act_on_entry_turn = True
        unit.move_used = False
        unit.normal_move_actions_used = unit.normal_move_steps_used = 0
        unit.attacks_used = 0
        unit.performed_active_skill = False
        unit.moved_this_turn = False
        unit.actions_taken_this_turn = []
        unit.clear_end_of_turn_shields()
        battle.add_unit(unit, cell, trigger_enter_effects=False)
        battle.destroyed_units = [old for old in battle.destroyed_units if old.unit_id != unit.unit_id]
        battle.notify_destroyed_hero_count_changed()
        battle.log_public_event(f"{unit.name} 被{actor.name}召回，归其阵营。", source=actor, target=unit)


class LeopardBeastSeparationSkill(Skill):
    """Create one active current-state copy, then choose the surviving body."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("beast_separation", "兽性分离",
                         "每本人回合一次且仅轮初；复制当前身体。复制体可当轮行动；再次使用时选一具身体留下。",
                         max_uses_per_turn=1, target_mode="cell")

    def own_clones(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if unit.is_clone and unit.alive and not unit.banished
                and unit.position is not None and unit.summoner_id == actor.unit_id]

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill is not self and self.own_clones(battle, actor):
            return True, "兽性分离的复制体仍在场，本体只能使用兽性分离。"
        return False, ""

    @staticmethod
    def new_clone(actor: Unit, *, probe: bool = False) -> Unit:
        clone = deepcopy(actor)
        clone.unit_id = "leopard-beast-placement-probe" if probe else build_unit_id("leopard_beast_copy")
        clone.position = None
        clone.last_position = None
        clone.is_summon = True
        clone.is_clone = True
        clone.sync_health_with_source = True
        clone.statuses = [status for status in clone.statuses
                          if not getattr(status, "internal_clone_link", False)]
        clone.summoner_id = actor.unit_id
        clone.skills = [skill for skill in clone.skills
                        if not isinstance(skill, LeopardBeastSeparationSkill)]
        for skill in clone.skills:
            skill.uses_this_turn = 0
            skill.uses_this_battle = 0
            skill.cooldown_remaining = 0
            skill._uses_turn_number = -1
        clone.move_used = False
        clone.normal_move_actions_used = clone.normal_move_steps_used = 0
        clone.attacks_used = 0
        clone.performed_active_skill = False
        clone.moved_this_turn = False
        clone.actions_taken_this_turn = []
        clone.turn_ready = True
        clone.can_act_on_entry_turn = True
        return clone

    def legal_landings(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        probe = self.new_clone(actor, probe=True)
        return [cell for x in range(battle.width) for y in range(battle.height)
                if (cell := Position(x, y))
                and battle.unit_distance_to_cell(actor, cell) <= actor.targeting_range()
                and battle.can_place_unit(probe, cell)]

    def chosen_body(self, battle: Battle, actor: Unit,
                    payload: dict[str, Any]) -> Unit:
        selected = str(payload.get("retain_unit_id") or "")
        for body in [actor, *self.own_clones(battle, actor)]:
            if body.unit_id == selected:
                return body
        raise ActionError("请选择要留下的本体或复制体。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.is_clone:
            return False, "复制体不能使用兽性分离。"
        if actor.actions_taken_this_turn or actor.moved_this_turn or actor.attacks_used:
            return False, "兽性分离只能在本人回合开始时使用。"
        if self.own_clones(battle, actor):
            if payload:
                try:
                    self.chosen_body(battle, actor, payload)
                except ActionError as exc:
                    return False, str(exc)
            return True, ""
        cells = self.legal_landings(battle, actor)
        if not cells:
            return False, "当前范内没有合法复制落格。"
        if payload:
            try:
                cell = Position(int(payload["x"]), int(payload["y"]))
            except (KeyError, TypeError, ValueError):
                return False, "请选择合法的复制落格。"
            if cell not in cells:
                return False, "复制落格不在当前范内。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        clones = self.own_clones(battle, actor)
        if not clones:
            return {"cells": positions_to_dict(self.legal_landings(battle, actor)),
                    "target_unit_ids": [], "secondary_cells": [], "requires_target": True}
        bodies = [actor, *clones]
        return {"cells": positions_to_dict(cell for body in bodies
                                            for cell in battle.unit_cells(body)),
                "target_unit_ids": [body.unit_id for body in bodies],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_cell", "target_key": "retain_unit_id",
                              "subject_label": "保留身体", "candidates": [
                                  {"id": body.unit_id, "name": body.name,
                                   "cells": positions_to_dict(battle.unit_cells(body))}
                                  for body in bodies]}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        base = {"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}
        clones = self.own_clones(battle, actor)
        if clones:
            return [{**base, "retain_unit_id": body.unit_id,
                     "x": body.position.x, "y": body.position.y}
                    for body in [actor, *clones] if body.position is not None]
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None
                   and battle.unit_can_be_selected(unit, actor=actor)[0]]
        cells = sorted(self.legal_landings(battle, actor), key=lambda cell: (
            min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies), default=99),
            cell.y, cell.x))
        return [{**base, "x": cell.x, "y": cell.y} for cell in cells[:8]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        clones = self.own_clones(battle, actor)
        if clones:
            try:
                body = self.chosen_body(battle, actor, payload)
            except ActionError:
                return -1000.0
            threats = [enemy for enemy in battle.enemy_units(actor.player_id)
                       if enemy.alive and enemy.position is not None
                       and battle.unit_can_be_selected(enemy, actor=actor)[0]]
            exposure = sum(1 for enemy in threats if battle.distance_between_units(body, enemy)
                           <= enemy.targeting_range())
            return (14.0 + body.current_hp * 65.0 + body.current_mana * 6.0
                    + body.total_shields() * 12.0 - exposure * 20.0)
        if not payload or payload.get("x") is None or payload.get("y") is None:
            return -1000.0
        cell = Position(int(payload["x"]), int(payload["y"]))
        if cell not in self.legal_landings(battle, actor):
            return -1000.0
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if enemy.alive and enemy.position is not None
                   and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        if not enemies:
            return -1000.0
        near = min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies)
        danger = sum(1 for enemy in enemies if battle.unit_distance_to_cell(enemy, cell)
                     <= enemy.targeting_range())
        return 26.0 + max(0, 4 - near) * 9.0 - danger * 15.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        clones = self.own_clones(battle, actor)
        if not clones:
            cell = Position(int(payload["x"]), int(payload["y"]))
            clone = self.new_clone(actor)
            if not battle.can_place_unit(clone, cell):
                raise ActionError("兽性分离的复制落格已被占用。")
            battle.summon_unit(clone, cell, summoner=actor)
            clone.turn_ready = True
            swapped = maybe_swap_new_clones(battle, actor, [clone])
            battle.log_public_event(f"{actor.name} 兽性分离，复制体本轮可以行动"
                                    + ("，并与己方同名复制体换位。" if swapped else "。"),
                                    source=actor, target=clone)
            return
        chosen = self.chosen_body(battle, actor, payload)
        if chosen is not actor:
            actor.position = chosen.position
            actor.current_hp = min(actor.max_health, chosen.current_hp)
            actor.current_mana = min(actor.max_mana(), chosen.current_mana)
            actor.shields = chosen.shields
            actor.temporary_shields = deepcopy(chosen.temporary_shields)
            actor.protection_shields = deepcopy(chosen.protection_shields)
            actor.dodge_charges = chosen.dodge_charges
            for status in list(actor.statuses):
                actor.remove_status(status, battle)
            for status in chosen.statuses:
                replicated = deepcopy(status)
                if getattr(replicated, "source_unit_id", None) == chosen.unit_id:
                    replicated.source_unit_id = actor.unit_id
                actor.add_status(replicated, source=actor)
        for clone in clones:
            clone.alive = False
            clone.current_hp = 0
        battle.cleanup_dead_units()
        battle.sync_linked_units()
        battle.log_public_event(f"{actor.name} 兽性收束，保留{'原本体' if chosen is actor else '复制体状态'}。",
                                source=actor, target=actor)


class LeopardDistanceGuardTrait(Trait):
    """Resolve distance at the actual HP-loss step, after shields and defense."""

    def __init__(self) -> None:
        super().__init__("豹头近远防御", "远程生命伤害-1；近战生命伤害有1/2概率完全无效。")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        source = ctx.source
        if (owner is None or ctx.target is not owner or ctx.raw_damage is None
                or ctx.raw_damage <= 0 or source is None or source is owner
                or source.position is None or owner.position is None):
            return
        if battle.distance_between_units(source, owner) > 1:
            ctx.raw_damage = max(0.0, ctx.raw_damage - 1.0)
        else:
            ctx.complete_block_chance = 1.0 - (1.0 - ctx.complete_block_chance) * 0.5
            ctx.complete_block_label = "豹头近战免伤"
