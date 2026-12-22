"""R311: three living swords with separate summon and equipment lifecycles."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, HealContext, Position, Skill, Stats, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.mechanics.puppet_equipment import (
    PuppetEquipSkill, PuppetEquipmentTrait, PuppetHostStatus, PuppetUnequipSkill,
)


SWORD_DATA = {
    "avalon": ("圣剑。阿瓦隆", Stats(attack=0, defense=3, speed=5, attack_range=1, mana=0)),
    "gallban": ("圣剑。伽勒班", Stats(attack=3, defense=3, speed=5, attack_range=1, mana=0)),
    "phoenix": ("神剑。不死鸟", Stats(attack=0, defense=3, speed=2, attack_range=1, mana=0)),
}


class LivingSword(AbstractHero):
    hero_code = "forged_living_sword"
    hero_name = "圣剑"
    role = "剑士"
    attribute = "土"
    race = "道具"
    level = 1
    base_stats = SWORD_DATA["avalon"][1]
    stat_minimums = {"attack": 0.0, "mana": 0.0}
    raw_skill_text = "装备／重现"
    raw_trait_text = "可成为不占格的活体装备。"

    def __init__(self, player_id: int, kind: str) -> None:
        self.kind = kind
        self.hero_name, self.base_stats = SWORD_DATA[kind]
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return [PhoenixReviveSkill()] if self.kind == "phoenix" else [SwordEquipSkill()]

    def build_traits(self) -> list[Trait]:
        return [SwordEquipmentTrait(self.kind)]


class SwordCancelSkill(PuppetUnequipSkill):
    def __init__(self, sword_id: str, sword_name: str) -> None:
        # Source gives no instant timing or additional cost to the host's 取消.
        Skill.__init__(self, f"sword_cancel:{sword_id}", f"取消·{sword_name}",
                       "选择宿主周围合法空格，同一把剑以装备时状态回场。",
                       max_uses_per_turn=1, target_mode="cell")
        self.puppet_id = sword_id

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        sword = battle.units.get(self.puppet_id)
        is_phoenix = isinstance(sword, LivingSword) and sword.kind == "phoenix"
        super().execute(battle, actor, payload)
        if is_phoenix and actor.alive:
            actor.alive = False
            battle.log_public_event(f"{actor.name} 因神剑。不死鸟结束装备而破坏。", target=actor)
            battle.cleanup_dead_units()


class SwordHostStatus(PuppetHostStatus):
    def __init__(self, sword: LivingSword, trait: SwordEquipmentTrait) -> None:
        super().__init__(sword, trait)
        self.kind = sword.kind
        self.detach_skill = SwordCancelSkill(sword.unit_id, sword.name)
        self._phoenix_release_handled = False
        if self.kind == "avalon":
            self.description = "守+2；仅宿主本人回合开始时血+1/4。"
        elif self.kind == "gallban":
            self.description = "攻-1；每本人回合普攻和普通移动次数各+2。"
        else:
            self.description = "神剑。不死鸟结束装备时，宿主破坏。"

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + 2 if self.kind == "gallban" else value

    def modify_normal_move_actions_per_turn(self, value: int) -> int:
        return value + 2 if self.kind == "gallban" else value

    def on_owner_turn_start(self, battle: Battle) -> None:
        host = self.owner
        if self.kind == "avalon" and host is not None and host.alive:
            battle.heal(HealContext(source=host, target=host, amount=0.25,
                                    action_name="圣剑。阿瓦隆"))

    def on_removed(self, battle: Battle) -> None:
        host = self.owner
        super().on_removed(battle)
        if (self.kind == "phoenix" and not self.detaching
                and not self._phoenix_release_handled and host is not None and host.alive):
            self._phoenix_release_handled = True
            host.alive = False
            battle.log_public_event(f"{host.name} 因神剑。不死鸟结束装备而破坏。", target=host)
            battle.cleanup_dead_units()


class SwordEquipmentTrait(PuppetEquipmentTrait):
    def __init__(self, kind: str) -> None:
        self.kind = kind
        defense, attack = (2, 0) if kind == "avalon" else (0, -1 if kind == "gallban" else 0)
        super().__init__(f"{SWORD_DATA[kind][0]}装备", defense=defense)
        self.attack_bonus = attack

    def make_host_status(self, puppet: Unit) -> SwordHostStatus:
        assert isinstance(puppet, LivingSword)
        status = SwordHostStatus(puppet, self)
        status.attack_delta = self.attack_bonus
        return status

    def ai_equipment_value(self, battle: Battle, host: Unit) -> float:
        if self.kind == "avalon":
            return 40.0 + (16.0 if host.current_hp < host.max_health else 0.0)
        if self.kind == "gallban":
            return 22.0 + host.stat("attack") * 7.0 + host.stat("speed") * 3.0
        return 30.0


class SwordEquipSkill(PuppetEquipSkill):
    def __init__(self) -> None:
        Skill.__init__(self, "sword_equip", "装备",
                       "选择范内己方剑士武将，把本剑作为不占格道具装备给他。",
                       max_uses_per_turn=1, target_mode="unit")

    def valid_hosts(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [host for host in super().valid_hosts(battle, actor)
                if host.role == "剑士" and not host.is_summon and not host.is_clone]


class SwordSummonSkill(Skill):
    public_summon_type = LivingSword

    def public_summon_overrides(self, actor):
        name, stats = SWORD_DATA[self.kind]
        return {"name": name, "stats": stats.to_dict(), "skill_text": "重现" if self.kind == "phoenix" else "装备"}

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    is_ultimate = True

    def __init__(self, kind: str) -> None:
        self.kind = kind
        name = SWORD_DATA[kind][0]
        super().__init__(f"forge_{kind}", name, f"本场一次；在周围合法格召唤{name}。",
                         max_uses_per_battle=1, target_mode="cell")

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        body = set(battle.unit_cells(actor))
        probe = LivingSword(actor.player_id, self.kind)
        return sorted((cell for cell in set(square_around_cells(battle, list(body), radius=1)) - body
                       if battle.can_place_unit(probe, cell)), key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "周围没有可召剑的合法格。"
        if payload and any(key in payload for key in ("x", "y", "position", "cell")):
            try:
                if payload_position(payload) not in cells:
                    return False, "请选择周围合法召剑格。"
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择周围合法召剑格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            raise ActionError("召剑落格已失效。")
        return [cell]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if self.kind == "phoenix":
            dead_swordsmen = [unit for unit in battle.destroyed_units
                              if not unit.alive and unit.player_id == actor.player_id
                              and unit.role == "剑士" and not unit.is_summon and not unit.is_clone]
            if not dead_swordsmen:
                return -25.0
            return 48.0 + max(unit.stat("attack") * 7.0 + unit.stat("defense") * 3.0
                              for unit in dead_swordsmen)
        foes = [unit for unit in battle.enemy_units(actor.player_id)
                if unit.alive and unit.position is not None]
        nearest = min((battle.unit_distance_to_cell(enemy, cell) for enemy in foes), default=8)
        allied_swordsmen = sum(1 for unit in battle.hero_units(actor.player_id)
                              if unit.alive and unit.role == "剑士")
        return 25.0 + min(3, allied_swordsmen) * 9.0 + max(0.0, 4.0 - nearest) * 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        sword = LivingSword(actor.player_id, self.kind)
        battle.summon_unit(sword, cell, summoner=actor)
        battle.log_public_event(f"{actor.name} 锻造 {sword.name}。", source=actor, target=sword)


class OneUltimatePerTurn(Trait):
    def __init__(self) -> None:
        super().__init__("单轮一剑", "每个本人回合至多使用一次大招。")

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if (actor is self.owner and skill.is_ultimate
                and any(other is not skill and other.is_ultimate and other.uses_this_turn > 0
                        for other in actor.skills)):
            return True, "本回合已使用一项大招。"
        return False, ""


class PhoenixReviveSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("phoenix_reappear", "重现",
                         "选择己方已破坏的剑士武将，在神剑当前格重现并立即装备；魔满、血1/8，不重置大招。",
                         max_uses_per_turn=1, target_mode="cell")

    def candidates(self, battle: Battle, actor: Unit) -> list[Unit]:
        if actor.position is None:
            return []
        return [unit for unit in battle.destroyed_units
                if not unit.alive and unit.unit_id not in battle.units
                and unit.player_id == actor.player_id and unit.role == "剑士"
                and not unit.is_summon and not unit.is_clone
                and battle.unit_entry_allowed(unit)[0]
                and battle.can_place_unit(unit, actor.position, ignore=actor, mover=unit)]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> Unit:
        unit_id = str(payload.get("revive_unit_id") or "")
        target = next((unit for unit in self.candidates(battle, actor) if unit.unit_id == unit_id), None)
        if target is None:
            raise ActionError("须选择可在神剑所在格重现的己方已破坏剑士。")
        return target

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.candidates(battle, actor):
            return False, "没有可重现的己方已破坏剑士及合法落格。"
        if payload and "revive_unit_id" in payload:
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cell = actor.position
        return {"cells": positions_to_dict([cell] if cell else []),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "revive_unit_cell", "candidates": [
                    {"id": unit.unit_id, "name": unit.name, "cells": positions_to_dict([cell])}
                    for unit in self.candidates(battle, actor)]}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        self.selected(battle, actor, payload)
        if actor.position is None or payload_position(payload) != actor.position:
            raise ActionError("重现落格须为神剑当前格。")
        return [actor.position]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "revive_unit_id": unit.unit_id, "x": actor.position.x, "y": actor.position.y}
                for unit in self.candidates(battle, actor) if actor.position is not None]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        return 50.0 + target.stat("attack") * 8.0 + target.stat("defense") * 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = self.selected(battle, actor, payload)
        cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        for status in list(target.statuses):
            if status.duration is not None:
                target.remove_status(status, battle)
        actor.position = None
        target.alive = True
        target.banished = False
        target.current_hp = min(target.max_health, 0.125)
        target.current_mana = target.max_mana()
        target.turn_ready = False
        target.can_act_on_entry_turn = False
        target.move_used = False
        target.normal_move_actions_used = 0
        target.normal_move_steps_used = 0
        target.attacks_used = 0
        target.performed_active_skill = False
        target.moved_this_turn = False
        target.actions_taken_this_turn = []
        target.clear_end_of_turn_shields()
        battle.add_unit(target, cell, trigger_enter_effects=False)
        battle.destroyed_units = [unit for unit in battle.destroyed_units if unit.unit_id != target.unit_id]
        battle.notify_destroyed_hero_count_changed()
        trait = next(item for item in actor.traits if isinstance(item, SwordEquipmentTrait))
        status = trait.make_host_status(actor)
        status.is_skill_effect = False
        target.add_status(status, source=actor)
        if status not in target.statuses:
            actor.position = cell
            battle.log_public_event(f"{target.name} 重现，但神剑装备被阻止。", source=actor, target=target)
            return
        actor.equipped_to_id = target.unit_id
        battle.log_public_event(f"{actor.name} 令 {target.name} 以血1/8、魔满重现并成为其装备；大招记录保留。",
                                source=actor, target=target)
