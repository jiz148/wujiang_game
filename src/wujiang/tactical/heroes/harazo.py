"""R237 真六武冢。原臧: clan sacrifice, lethal guard and return."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, QueuedAction,
    Skill, StatusEffect, Trait, Unit, direct_scoring,
)
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.clan_guard import (
    ClanGuardTraitBase, ClanLethalGuardField, present,
)


def _clan(unit: Unit) -> bool:
    return "六武冢" in unit.name or "紫炎" in unit.name


def _anchors(battle: Battle, owner: Unit) -> list[Unit]:
    return [unit for unit in battle.all_units() if unit is not owner and present(unit) and _clan(unit)
            and (unit.player_id == owner.player_id
                 or battle.unit_can_be_selected(unit, actor=owner)[0])]


def _return_cells(battle: Battle, owner: Unit) -> list[Position]:
    cells = {cell for ally in _anchors(battle, owner)
             for body in battle.unit_cells(ally) for cell in battle.neighbors(body)
             if battle.can_place_unit(owner, cell, mover=owner)}
    return sorted(cells, key=lambda cell: (cell.y, cell.x))


class HarazoArmorStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("六武冢的爆铠", attack_delta=2, defense_delta=2, speed_delta=2,
                         duration=1, tick_scope="owner_turn_end",
                         description="攻、守、速各+2，至下个本人进攻回合结束。")


class HarazoBurstArmorSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("harazo_burst_armor", "六武冢的爆铠",
                         "本场一次；破坏自己，使周围11×11的己方六武冢或紫炎攻守速各+2至下个本人轮结束。",
                         max_uses_per_battle=1, target_mode="self")
        self.is_ultimate = True

    def beneficiaries(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.effect_units(battle.player_units(actor.player_id), ignore=actor)
                if present(unit) and _clan(unit)
                and battle.distance_between_units(actor, unit) <= 5]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        units = self.beneficiaries(battle, actor)
        return {"cells": positions_to_dict([cell for unit in units for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in units],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.beneficiaries(battle, actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        allies = self.beneficiaries(battle, actor)
        return (sum(20 + unit.level * 7 + min(25, unit.current_hp * 3) for unit in allies)
                - actor.level * 25 - actor.current_hp * 9)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for ally in self.beneficiaries(battle, actor):
            ally.add_status(HarazoArmorStatus(), source=actor)
            battle.record_skill_effect(ally)
        battle.log_public_event(f"{actor.name} 破开爆铠，鼓舞周围六武冢。", source=actor)
        actor.current_hp = 0
        actor.alive = False
        battle.cleanup_dead_units()


class HarazoGuardField(ClanLethalGuardField):
    def eligible_guard_target(self, battle: Battle, ctx: DamageContext) -> Unit | None:
        owner = super().eligible_guard_target(battle, ctx)
        return owner if owner is not None and ctx.target.player_id == owner.player_id else None


class HarazoGuardTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("原臧六武冢代受", "周围11×11的己方同族面临致命伤时，可代其承受完整伤害和效果。")

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = HarazoGuardField(self.owner.unit_id)
        battle.add_field_effect(self.field, source=self.owner)


class HarazoReturnField(BattleFieldEffect):
    ai_optional_choice_owned = True

    def __init__(self, owner: Unit) -> None:
        super().__init__("原臧待回场", "有六武冢或紫炎在场时，可在任一武将回合开始满状态回场。")
        self.source_unit_id = owner.unit_id
        self.source_player_id = owner.player_id

    def body(self, battle: Battle) -> Unit | None:
        return next((unit for unit in battle.destroyed_units
                     if unit.unit_id == self.source_unit_id and not unit.alive), None)

    def available(self, battle: Battle) -> tuple[Unit | None, list[Position]]:
        owner = self.body(battle)
        if owner is None or not battle.unit_entry_allowed(owner)[0]:
            return None, []
        return owner, _return_cells(battle, owner)

    def delays_elimination(self, battle: Battle, eliminated_player_id: int) -> bool:
        return eliminated_player_id == self.source_player_id and bool(self.available(battle)[1])

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        owner, cells = self.available(battle)
        if owner is None or not cells:
            return
        options = [f"{cell.x},{cell.y}" for cell in cells]
        controller = next((unit for unit in battle.player_units(owner.player_id) if present(unit)), owner)
        choice = battle.optional_position_choice(
            controller, options, action_name="原臧：选择六武冢周围回场格（可放弃）",
            kind="optional_placement", choice_context={"harazo_return": owner.unit_id,
                                                       "source_unit_id": owner.unit_id,
                                                       "placement_cells": positions_to_dict(cells)},
        )
        if choice not in options:
            return
        landing = cells[options.index(choice)]
        if not battle.restore_destroyed_hell_ally(owner, landing):
            return
        owner.current_hp = owner.max_health
        owner.current_mana = owner.max_mana()
        battle.log_public_event(f"{owner.name} 在六武冢周围满状态回场。", target=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("choice_context") or {}).get("harazo_return") != self.source_unit_id:
            return None
        owner, cells = self.available(battle)
        if owner is None:
            # Optional turn-start choices are scored against the rolled-back
            # declaration state; the corpse exists only in the prompt snapshot.
            owner = battle.units.get(self.source_unit_id)
            cells = [Position(int(item["x"]), int(item["y"]))
                     for item in (prompt.get("choice_context") or {}).get("placement_cells", [])]
        if owner is None:
            return -1000.0
        try:
            x, y = (int(piece) for piece in choice.split(",", 1))
        except (TypeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        if cell not in cells:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(owner.player_id) if present(unit)]
        danger = sum(max(0, 2 - battle.unit_distance_to_cell(unit, cell)) * unit.stat("attack")
                     for unit in enemies)
        offense = sum(max(0, 2 - battle.unit_distance_to_cell(unit, cell)) * 25 for unit in enemies)
        return 100 + offense - danger * 3


class HarazoReturnTrait(Trait):
    def __init__(self) -> None:
        super().__init__("六武冢再临", "只要场上有六武冢或紫炎，本人死后可在每武将轮开始满状态回到其周围。")
        self.field: HarazoReturnField | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = HarazoReturnField(self.owner)
        battle.add_field_effect(self.field, source=self.owner)

    def on_restored_by_apocalypse(self, battle: Battle) -> None:
        self.on_enter_battle(battle)


_DIRECTIONS = ((1, 0), (-1, 0), (0, 1), (0, -1))


def _cardinal_melee_targets(battle: Battle, origin: Position, enemies: list[Unit]) -> list[Unit]:
    facing = {origin.offset(dx, dy) for dx, dy in _DIRECTIONS}
    return [unit for unit in enemies if any(cell in facing for cell in battle.unit_cells(unit))]


class HarazoWeaponMasterSkill(Skill):
    ai_payload_value_owned = True
    ai_optional_choice_owned = True
    ai_enemy_impact_requirement = False
    is_displacement_skill = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("harazo_weapon_master", "六武冢的武器大师",
                         "每本人轮一次；公开掷六面骰，先移动至多骰点数格，再朝一个方向攻击骰点数次。",
                         max_uses_per_turn=1, target_mode="self")

    def destinations(self, battle: Battle, actor: Unit, steps: int) -> list[Position]:
        return ([actor.position] if actor.position is not None else []) + battle.reachable_positions(
            actor, max_distance=steps)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor, 6)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": False,
                "dice": "1d6", "choice_after_roll": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if present(unit)]
        if not enemies:
            return -1000.0
        current = min(battle.distance_between_units(actor, unit) for unit in enemies)
        return max((85 if _cardinal_melee_targets(battle, cell, enemies)
                    else 12 * max(0, current - min(battle.unit_distance_to_cell(unit, cell)
                                                   for unit in enemies)))
                   for cell in self.destinations(battle, actor, 3)) - 8

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        data = prompt.get("choice_context") or {}
        if data.get("harazo_weapon_master") != actor.unit_id:
            return None
        if data.get("stage") == "landing":
            try:
                x, y = (int(piece) for piece in choice.split(",", 1))
            except (TypeError, ValueError):
                return -1000.0
            cell = Position(x, y)
            if cell not in self.destinations(battle, actor, int(data.get("steps", 0))):
                return -1000.0
            enemies = [unit for unit in battle.enemy_units(actor.player_id) if present(unit)]
            reach = 90 if _cardinal_melee_targets(battle, cell, enemies) else max(
                (50 - 20 * battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=-100)
            return (reach
                    - sum(5 * unit.stat("attack") for unit in enemies
                          if battle.unit_distance_to_cell(unit, cell) <= unit.targeting_range()))
        if data.get("stage") == "direction":
            try:
                dx, dy = (int(piece) for piece in choice.split(",", 1))
            except (TypeError, ValueError):
                return -1000.0
            landing = data.get("landing_cell") or {}
            try:
                origin = Position(int(landing["x"]), int(landing["y"]))
            except (KeyError, TypeError, ValueError):
                origin = actor.position
            if (dx, dy) not in _DIRECTIONS or origin is None:
                return -1000.0
            cell = origin.offset(dx, dy)
            return sum(90 + unit.level * 5 for unit in battle.enemy_units(actor.player_id)
                       if present(unit) and cell in battle.unit_cells(unit))
        return None

    @staticmethod
    def _resolve_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        for target_id in queued.target_unit_ids:
            target = battle.units.get(target_id)
            if target is None or not present(target) or target.player_id == actor.player_id:
                continue
            battle.resolve_attack_damage(actor, target, action_name="六武冢的武器大师",
                                         tags={"harazo_weapon_master", "area_attack"},
                                         payload={"single_hit_per_recipient": True})

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        rolled = 3 if direct_scoring() or getattr(battle, "_ai_probe_active", False) else battle.roll_die(
            6, action_name="六武冢武器大师六面骰", beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 的武器大师掷出 {rolled}。", source=actor)
        choices = self.destinations(battle, actor, rolled)
        options = [f"{cell.x},{cell.y}" for cell in choices]
        selected = battle.optional_position_choice(
            actor, options, action_name="武器大师：选择移动落格", kind="required_placement",
            choice_context={"harazo_weapon_master": actor.unit_id, "stage": "landing", "steps": rolled,
                            "placement_cells": positions_to_dict(choices)},
        )
        if selected not in options:
            return
        landing = choices[options.index(selected)]
        if landing != actor.position:
            try:
                moved = battle.move_unit(actor, landing, via_skill=True, max_distance=rolled,
                                         tags={self.code})
            except ActionError:
                return
            if moved.cancelled or not present(actor):
                return
        directions = [f"{dx},{dy}" for dx, dy in _DIRECTIONS]
        direction = battle.optional_position_choice(
            actor, directions, action_name="武器大师：选择攻击方向", kind="required_option_selection",
            choice_context={"harazo_weapon_master": actor.unit_id, "stage": "direction",
                            "landing_cell": actor.position.to_dict(),
                            "option_labels": {f"{dx},{dy}": f"方向 {dx:+d},{dy:+d}" for dx, dy in _DIRECTIONS}},
        )
        if direction not in directions or actor.position is None:
            return
        dx, dy = (int(piece) for piece in direction.split(",", 1))
        cell = actor.position.offset(dx, dy)
        targets = [unit for unit in battle.enemy_units(actor.player_id)
                   if present(unit) and cell in battle.unit_cells(unit)]
        for index in range(rolled):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"武器大师第{index + 1}击", effect_code="harazo_weapon_hit",
                target_units=targets, target_cells=[cell], include_cell_units=False,
                payload={"origin_action_type": "attack"}, effect_resolver=self._resolve_hit,
            )
