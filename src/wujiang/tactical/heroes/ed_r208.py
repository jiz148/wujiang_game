"""R208 Ed: a living equipment hero with a separate original-owner turn slot."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, QueuedAction,
    Skill, StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class EdHostStatus(StatusEffect):
    """The host owns the payment coin; Ed owns the resulting permanent stats."""

    def __init__(self, ed_id: str) -> None:
        super().__init__("埃德附体宿主", "主动费魔技能独立掷币：成功免魔、现血减半，埃德攻守速各+1。")
        self.ed_id = ed_id
        self._pending_bonus = False
        self._detaching = False

    def ed(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.ed_id)
        return unit if _present(unit) and getattr(unit, "attached_to_unit_id", None) == self.owner.unit_id else None

    def modify_committed_skill_mana_cost(self, battle: Battle, actor: Unit,
                                         skill: Skill, cost: float) -> float:
        if actor is not self.owner or cost <= 0 or skill.timing != "active" or self.ed(battle) is None:
            return cost
        if direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return cost / 2
        self._pending_bonus = battle.roll_chance(0.5, action_name="埃德免魔硬币",
                                                  beneficiary_player_id=actor.player_id)
        battle.log_public_event(
            f"{actor.name} 使用【{skill.name}】掷埃德免魔硬币："
            f"{'免魔并半血' if self._pending_bonus else '照常付魔'}。",
            source=actor, target=actor,
        )
        return 0.0 if self._pending_bonus else cost

    def on_own_skill_prepaid(self, battle: Battle, actor: Unit, skill: Skill,
                             *, used_extra_turn_use: bool) -> None:
        if not self._pending_bonus or actor is not self.owner:
            return
        self._pending_bonus = False
        ed = self.ed(battle)
        if ed is None:
            return
        actor.current_hp = round(actor.current_hp / 2, 4)
        for stat in ("attack", "defense", "speed"):
            setattr(ed.base_stats, stat, getattr(ed.base_stats, stat) + 1)
        battle.log_public_event(f"{actor.name} 现血减半；{ed.name} 攻守速各 +1。",
                                source=ed, target=actor)

    def on_owner_removed(self, battle: Battle) -> None:
        self._release_ed(battle)

    def on_removed(self, battle: Battle) -> None:
        self._release_ed(battle)

    def _release_ed(self, battle: Battle) -> None:
        if self._detaching:
            return
        ed = battle.units.get(self.ed_id)
        if ed is None:
            return
        attachment = ed.get_status("埃德附体")
        if isinstance(attachment, EdAttachedStatus):
            ed.remove_status(attachment, battle)

    def sync_linked_state(self, battle: Battle) -> None:
        if self.owner is not None and self in self.owner.statuses and self.ed(battle) is None:
            self.owner.remove_status(self, battle)


class EdAttachedStatus(StatusEffect):
    """Ed follows the host without occupying a cell, yet retains his own turn."""

    provided_flags = ("cannot_move", "cannot_attack", "cannot_be_targeted")
    removes_board_presence = True

    def __init__(self, host_id: str) -> None:
        super().__init__("埃德附体", "作为道具附在目标身上；本人轮可解除附体。")
        self.host_id = host_id
        self.last_host_position: Position | None = None
        self.chosen_landing: Position | None = None

    def bind(self, owner: Unit) -> EdAttachedStatus:
        super().bind(owner)
        owner.attached_to_unit_id = self.host_id
        for flag in self.provided_flags:
            setattr(owner, flag, True)
        return self

    def host(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.host_id)
        return unit if unit is not None and unit.alive else None

    def sync_linked_state(self, battle: Battle) -> None:
        owner, host = self.owner, self.host(battle)
        if owner is None or not owner.alive:
            return
        if host is None:
            owner.remove_status(self, battle)
            return
        position = getattr(host, "_resolution_actual_position", host.position)
        if position is not None:
            self.last_host_position = position
            if not hasattr(owner, "_resolution_actual_position"):
                owner.position = position
        owner.banished = host.banished

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        if ctx.unit.unit_id == self.host_id and not ctx.cancelled:
            self.sync_linked_state(battle)

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        if destroyed_unit.unit_id == self.host_id and self.owner is not None:
            self.owner.remove_status(self, battle)

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (False, "") if skill.code == "ed_detach" else (True, "附体期间只能解除附体。")

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.target is self.owner:
            ctx.cancelled, ctx.reason = True, "装备中的埃德不是场上受体。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner:
            ctx.cancelled, ctx.reason = True, "装备中的埃德不受场上伤害。"

    def on_before_heal(self, battle: Battle, ctx: HealContext) -> None:
        if ctx.target is self.owner:
            ctx.cancelled = True

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        owner.__dict__.pop("attached_to_unit_id", None)
        for flag in self.provided_flags:
            setattr(owner, flag, any(flag in getattr(status, "provided_flags", ())
                                     or getattr(status, "flag_name", "") == flag
                                     for status in owner.statuses if status is not self))
        host = battle.units.get(self.host_id)
        host_status = host.get_status("埃德附体宿主") if host is not None else None
        if isinstance(host_status, EdHostStatus) and host_status.ed_id == owner.unit_id:
            host_status._detaching = True
            host.remove_status(host_status, battle)
        if not owner.alive:
            return
        origin = ((host.position if host is not None else None)
                  or getattr(host, "last_position", None)
                  or self.last_host_position or owner.position)
        owner.banish_return_position = origin
        chosen = self.chosen_landing
        if chosen is not None and battle.can_place_unit(owner, chosen, ignore=owner, mover=owner):
            owner.position, owner.banished = chosen, False
            return
        options = battle.respawn_options_for(owner)
        if options:
            owner.position, owner.banished = options[0], False
        else:
            owner.position, owner.banished = origin, True
            battle.log_public_event(f"{owner.name} 暂无合法落格，等待回场。", source=owner)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["host_id"] = self.host_id
        return data


class EdPossessSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("ed_possess", "附体", "每本人回合一次；无伤命中范内一名可见单位并装备到其身上。",
                         max_uses_per_turn=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        if not _present(actor) or getattr(actor, "attached_to_unit_id", None):
            return []
        return [unit for unit in battle.all_units()
                if unit is not actor and _present(unit) and not getattr(unit, "is_terrain", False)
                and battle.unit_can_host_equipment(unit, actor)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        detach = actor.get_skill("ed_detach")
        detach.sync_turn_scope(battle)
        if detach.uses_this_turn:
            return False, "本回合已解除附体，不能再附体。"
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范内没有可附体的单位。"
        if payload and payload.get("target_unit_id") not in {unit.unit_id for unit in targets}:
            return False, "请选择范内可见的合法宿主。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for unit in targets for cell in battle.unit_cells(unit)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in self.targets(battle, actor)
                if unit.unit_id == payload.get("target_unit_id")]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        host = next(iter(self.get_target_units_for_payload(battle, actor, payload)), None)
        if host is None:
            return -1000.0
        if host.player_id != actor.player_id and (
            host.magic_immunity or host.skill_non_damage_effects_blocked()
            or host.total_shields() > 0 or host.dodge_charges > 0
        ):
            return -1000.0
        paid = sum(1 for skill in host.action_skills()
                   if skill.timing == "active" and skill.mana_cost > 0)
        if not paid:
            return -1000.0
        expected_hp_loss = host.current_hp * 0.5
        benefit = 42.0 + paid * 12.0 + (20.0 if host.player_id != actor.player_id else 0.0)
        if host.player_id == actor.player_id:
            if self._exposes_ally_to_lethal_attack(battle, actor, host):
                return -1000.0
            benefit -= expected_hp_loss * 60.0
        return benefit - (25.0 if actor.stat("attack") >= 3 else 0.0)

    @staticmethod
    def _exposes_ally_to_lethal_attack(battle: Battle, actor: Unit, host: Unit) -> bool:
        if host.physical_immunity or host.total_shields() or host.direct_effects_blocked():
            return False
        defense = host.stat("defense")
        for attacker in battle.enemy_units(actor.player_id):
            if (not battle.unit_can_be_selected(attacker, actor=actor)[0]
                    or not battle.attack_target_allowed(attacker, host)[0]):
                continue
            damage = battle.damage_rule.calculate_damage(attacker.stat("attack"), defense)
            if host.current_hp / 2 <= damage < host.current_hp:
                return True
        return False

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        host = battle.resolve_declared_target_unit(actor, payload)
        if host not in self.targets(battle, actor):
            return
        checked = battle.validate_target(actor, host, action_name=self.name, is_skill=True,
                                         is_hostile=host.player_id != actor.player_id,
                                         tags={"skill", self.code})
        if checked.cancelled:
            return
        host = checked.target
        if not battle.unit_can_host_equipment(host, actor):
            return
        host_status = EdHostStatus(actor.unit_id)
        host.add_status(host_status, source=actor)
        if host_status not in host.statuses:
            return
        attachment = EdAttachedStatus(host.unit_id)
        actor.add_status(attachment, source=actor)
        attachment.sync_linked_state(battle)
        battle.log_public_event(f"{actor.name} 无伤附体于 {host.name}。", source=actor, target=host)


class EdDetachSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("ed_detach", "解除附体", "每本人回合一次；在宿主周围选合法格回场，当轮可继续行动。",
                         max_uses_per_turn=1, target_mode="cell")

    @staticmethod
    def attachment(actor: Unit) -> EdAttachedStatus | None:
        status = actor.get_status("埃德附体")
        return status if isinstance(status, EdAttachedStatus) else None

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        status = self.attachment(actor)
        host = status.host(battle) if status is not None else None
        if host is None:
            return []
        body = set(battle.unit_cells(host))
        cells = {cell for origin in body for cell in battle.neighbors(origin)} - body
        return [cell for cell in sorted(cells, key=lambda pos: (pos.y, pos.x))
                if battle.can_place_unit(actor, cell, ignore=actor, mover=actor)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        possess = actor.get_skill("ed_possess")
        possess.sync_turn_scope(battle)
        if possess.uses_this_turn:
            return False, "本回合已附体，不能立即解除。"
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "宿主周围没有可回场的合法格。"
        if payload and payload.get("x") is not None:
            try:
                if payload_position(payload) not in cells:
                    return False, "请选择宿主周围合法格。"
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择宿主周围合法格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [payload_position(payload)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.destinations(battle, actor):
            return -1000.0
        status = self.attachment(actor)
        host = status.host(battle) if status else None
        if host is None:
            return -1000.0
        score = 18.0 - (30.0 if host.player_id == actor.player_id else 0.0)
        reach, attack = actor.targeting_range(), actor.stat("attack")
        origins = battle.unit_cells_at(actor, cell)
        best_hit = 0.0
        for enemy in battle.enemy_units(actor.player_id):
            if (enemy.physical_immunity or enemy.direct_effects_blocked() or enemy.total_shields()
                    or not battle.unit_can_be_selected(enemy, actor=actor)[0]):
                continue
            if not any(origin.distance_to(target) <= reach and battle.cells_are_straight_aligned(origin, target)
                       for origin in origins for target in battle.unit_cells(enemy)):
                continue
            damage = battle.damage_rule.calculate_damage(attack, enemy.stat("defense"))
            value = min(damage, enemy.current_hp) * 30.0
            if damage >= enemy.current_hp:
                value += 80.0
            best_hit = max(best_hit, value)
        return score + best_hit

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("解除附体的落格已失效。")
        status = self.attachment(actor)
        assert status is not None
        status.chosen_landing = cell
        actor.remove_status(status, battle)
        battle.log_public_event(f"{actor.name} 解除附体，在 ({cell.x},{cell.y}) 回场。", source=actor)


class EdUnchainableActionsTrait(Trait):
    """Enemies cannot join a chain against Ed's own attacks or skills."""

    def __init__(self) -> None:
        super().__init__("伪神器不可连锁", "此单位的攻击和技能不能被敌方连锁。")

    def blocks_target_reaction(self, battle: Battle, reactor: Unit,
                               queued_action: QueuedAction) -> bool:
        owner = self.owner
        return bool(owner is not None and queued_action.actor_id == owner.unit_id
                    and reactor.player_id != owner.player_id
                    and queued_action.action_type in {
                        "attack", "skill", "skill_effect", "reaction_skill"
                    })
