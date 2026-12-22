"""R265 source-confirmed speed toggle and near/far damage guard."""

from __future__ import annotations

from copy import copy, deepcopy
from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.clone_split import link_clone_health
from wujiang.tactical.heroes.mechanics.unit_copy import SharedManaCopy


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


class LeopardBeastCopy(SharedManaCopy):
    """Keep the chosen body's state, with fresh skill uses and the original mana pool."""

    hero_code = "leopard_beast_copy"

    def __init__(self, source: Unit) -> None:
        super().__init__(source.player_id, source)
        self.summoner_id = source.unit_id
        self.shields = source.shields
        self.temporary_shields = source.temporary_shields
        self.protection_shields = source.protection_shields
        self.dodge_charges = source.dodge_charges
        self.statuses = deepcopy([status for status in source.statuses
                                  if not getattr(status, "internal_clone_link", False)],
                                 {id(source): self})
        for status in self.statuses:
            if getattr(status, "source_unit_id", None) == source.unit_id:
                status.source_unit_id = self.unit_id

    def copy_skills(self, root: Unit) -> list[Skill]:
        return [skill for skill in super().copy_skills(root)
                if not isinstance(skill, LeopardBeastSeparationSkill)]


class LeopardBeastSeparationSkill(Skill):
    """Create one active current-state copy, then choose the surviving body."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("beast_separation", "兽性分离",
                         "每本人回合一次且仅轮初。复制体共用本体的魔，当轮可行动，不能再分离。本体只能再使用兽性分离，选择一具身体留下。",
                         max_uses_per_turn=1, target_mode="cell")

    def own_copies(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if isinstance(unit, LeopardBeastCopy) and unit.alive and not unit.banished
                and unit.position is not None and unit.summoner_id == actor.unit_id]

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and skill is not self and self.own_copies(battle, actor):
            return True, "兽性分离的复制体仍在场，本体只能使用兽性分离。"
        return False, ""

    def legal_landings(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        with isolated_ids():
            probe = LeopardBeastCopy(actor)
        return [cell for x in range(battle.width) for y in range(battle.height)
                if (cell := Position(x, y))
                and battle.unit_distance_to_cell(actor, cell) <= actor.targeting_range()
                and battle.can_place_unit(probe, cell, summoning=True)]

    def chosen_body(self, battle: Battle, actor: Unit,
                    payload: dict[str, Any]) -> Unit:
        selected = str(payload.get("retain_unit_id") or "")
        for body in [actor, *self.own_copies(battle, actor)]:
            if body.unit_id == selected:
                return body
        raise ActionError("请选择要留下的本体或复制体。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if isinstance(actor, LeopardBeastCopy):
            return False, "复制体不能使用兽性分离。"
        if actor.actions_taken_this_turn or actor.moved_this_turn or actor.attacks_used:
            return False, "兽性分离只能在本人回合开始时使用。"
        if self.own_copies(battle, actor):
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
        copies = self.own_copies(battle, actor)
        if not copies:
            return {"cells": positions_to_dict(self.legal_landings(battle, actor)),
                    "target_unit_ids": [], "secondary_cells": [], "requires_target": True}
        bodies = [actor, *copies]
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
        copies = self.own_copies(battle, actor)
        if copies:
            return [{**base, "retain_unit_id": body.unit_id,
                     "x": body.position.x, "y": body.position.y}
                    for body in [actor, *copies] if body.position is not None]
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
        copies = self.own_copies(battle, actor)
        if copies:
            try:
                body = self.chosen_body(battle, actor, payload)
            except ActionError:
                return -1000.0
            threats = [enemy for enemy in battle.enemy_units(actor.player_id)
                       if enemy.alive and enemy.position is not None
                       and battle.unit_can_be_selected(enemy, actor=actor)[0]]
            exposure = sum(1 for enemy in threats if battle.distance_between_units(body, enemy)
                           <= enemy.targeting_range())
            return (14.0 + body.current_hp * 65.0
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
        copies = self.own_copies(battle, actor)
        if not copies:
            cell = Position(int(payload["x"]), int(payload["y"]))
            body = LeopardBeastCopy(actor)
            if not battle.can_place_unit(body, cell, summoning=True):
                raise ActionError("兽性分离的复制落格已被占用。")
            battle.summon_unit(body, cell, summoner=actor)
            body.turn_ready = True
            link_clone_health(battle, actor, body)
            battle.log_public_event(f"{actor.name} 兽性分离，复制体共用魔力，本轮可以行动。",
                                    source=actor, target=body)
            return
        chosen = self.chosen_body(battle, actor, payload)
        if chosen is not actor:
            actor.position = chosen.position
            actor.current_hp = min(actor.max_health, chosen.current_hp)
            actor.shields = chosen.shields
            actor.temporary_shields = deepcopy(chosen.temporary_shields)
            actor.protection_shields = deepcopy(chosen.protection_shields)
            actor.dodge_charges = chosen.dodge_charges
            for status in list(actor.statuses):
                actor.remove_status(status, battle)
            for status in chosen.statuses:
                replicated = deepcopy(status, {id(chosen): actor})
                if getattr(replicated, "source_unit_id", None) == chosen.unit_id:
                    replicated.source_unit_id = actor.unit_id
                actor.add_status(replicated, source=actor)
        for body in copies:
            body.alive = False
            body.current_hp = 0
        battle.cleanup_dead_units()
        battle.sync_linked_units()
        battle.log_public_event(f"{actor.name} 兽性收束，保留{'原本体' if chosen is actor else '复制体状态'}。",
                                source=actor, target=actor)


class LeopardDistanceGuardTrait(Trait):
    """Resolve distance after shields. Only a positive melee hit rolls for a block."""

    def __init__(self) -> None:
        super().__init__("豹头近远防御", "远程伤害值-1；近战伤害有1/2概率完全无效。")

    def on_final_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        source = ctx.source
        if (owner is None or ctx.target is not owner or source is None or source is owner
                or source.position is None or owner.position is None):
            return
        if not ctx.is_melee_damage(battle):
            ctx.adjust_damage_power(-1)
        else:
            ctx.complete_block_chance = 1.0 - (1.0 - ctx.complete_block_chance) * 0.5
            ctx.complete_block_label = "豹头近战免伤"
