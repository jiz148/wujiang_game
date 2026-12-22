"""S先生的指令控制、替身与破魔指引。"""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill, Unit,
)
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.lone_traveler_watanuki import WatanukiHypnosisSkill


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class MrSCoincidenceSkill(WatanukiHypnosisSkill):
    """Reuse the complete, replay-validated controlled-action selection contract."""

    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__()
        self.code = "r159_coincidence"
        self.name = "偶然事件"
        self.description = "每本人轮一次；令任意可见敌方单位完成由本人指定的当前合法行动与方向。"
        self.mana_cost = 0
        self.max_uses_per_turn = 1

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [target for target in battle.enemy_units(actor.player_id)
                if _present(target) and battle.unit_can_be_selected(target, actor=actor)[0]]

    def reaction_window_timing(self, battle: Battle, actor: Unit,
                               payload: dict[str, Any]) -> str:
        # The order itself cannot be chained; the ordered action has its own window.
        return "after"

    def _control_value(self, battle: Battle, actor: Unit,
                       target: Unit, inner: dict[str, Any]) -> float:
        if inner["type"] == "attack":
            attacked = battle.units.get(str(inner.get("target_unit_id") or ""))
            if attacked is not None and battle.effect_recipient(attacked).player_id == target.player_id:
                return 35.0
        return super()._control_value(battle, actor, target, inner)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, inner = self.selected(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的偶然事件因目标行动变化而失效。", source=actor)
            return
        checked = battle.validate_target(
            actor, target, action_name=self.name, is_skill=True, is_hostile=True,
            ignore_magic_immunity=True, damage_target=False, tags={"skill", self.code},
        )
        if checked.cancelled or checked.target is not target or target.skill_non_damage_effects_blocked():
            return
        battle.log_public_event(f"{actor.name} 宣言{target.name}执行{inner['type']}。",
                                source=actor, target=target)
        with battle.controlled_action_context(target, forced_friendly_reactions=True):
            try:
                battle.start_action_or_chain(inner)
            except ActionError:
                battle.log_public_event(f"{target.name} 已无法完成偶然事件指定的行动。",
                                        source=actor, target=target)


class MrSSubstituteSkill(Skill):
    ai_optional_choice_owned = True
    requires_damage_choice = True

    def __init__(self) -> None:
        super().__init__("r159_substitute", "替身",
                         "受到致命伤害时，可选周围11×11内一名己方单位直接替死；本人恢复满状态。",
                         timing="passive", target_mode="self")

    def candidates(self, battle: Battle, owner: Unit) -> list[Unit]:
        if not _present(owner):
            return []
        return [unit for unit in battle.player_units(owner.player_id)
                if unit is not owner and _present(unit)
                and any(abs(origin.x - cell.x) <= 5 and abs(origin.y - cell.y) <= 5
                        for origin in battle.unit_cells(owner) for cell in battle.unit_cells(unit))]

    def can_react_to(self, battle: Battle, actor: Unit,
                     queued_action: Any) -> tuple[bool, str]:
        return False, "替身只在实际致命扣血时发动。"

    def on_final_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if owner is None or ctx.target is not owner or ctx.raw_damage < owner.current_hp:
            return
        if owner.cannot_use_skills or any(
            effect.blocks_skill_use(battle, owner, self)[0]
            for effect in battle.field_effects
            if not owner.direct_effects_blocked() or getattr(effect, "ignores_direct_effect_immunity", False)
        ):
            return
        candidates = self.candidates(battle, owner)
        if not candidates:
            return
        choice = battle.optional_position_choice(
            owner, [unit.unit_id for unit in candidates], action_name="替身：选择代替破坏的友军",
            kind="optional_unit_selection",
            choice_context={"r159_substitute": owner.unit_id,
                            "option_labels": {unit.unit_id: unit.name for unit in candidates}},
        )
        victim = next((unit for unit in candidates if unit.unit_id == choice), None)
        if victim is None:
            return
        ctx.raw_damage = 0.0
        ctx.modifier_receipts.add("r159_substitute")
        victim.current_hp = 0.0
        victim.alive = False
        victim._destroying_source_unit_id = owner.unit_id
        battle.log_public_event(f"{owner.name} 的替身使{victim.name}代替破坏。",
                                source=owner, target=victim)
        battle.cleanup_dead_units()
        for status in list(owner.statuses):
            if status.duration is not None:
                owner.remove_status(status, battle)
        owner.current_hp = owner.max_health
        owner.current_mana = owner.max_mana()

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or prompt.get("kind") != "optional_unit_selection"
                or (prompt.get("choice_context") or {}).get("r159_substitute") != actor.unit_id):
            return None
        if choice == "decline":
            return -1000.0
        victim = battle.units.get(choice)
        if victim not in self.candidates(battle, actor):
            return -1000.0
        return 100.0 + 12.0 * (actor.level - victim.level)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("替身只在本人受到致命伤害时选择发动。")


class MrSGuidanceSkill(Skill):
    requires_direct_unit_target_line = False
    target_cells_are_geometry_only = True
    is_displacement_skill = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("r159_guidance", "指引",
                         "每本人轮三次；全场破魔命中一个单位，令其瞬移至自身周围11×11内合法格。",
                         max_uses_per_turn=3, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def landings(self, battle: Battle, actor: Unit, target: Unit,
                 *, observer_view: bool = True) -> list[Position]:
        if not _present(target):
            return []
        body = battle.unit_cells(target)
        legal = []
        for y in range(battle.height):
            for x in range(battle.width):
                cell = Position(x, y)
                if (cell == target.position
                        or not any(abs(cell.x - origin.x) <= 5 and abs(cell.y - origin.y) <= 5
                                   for origin in body)
                        or not battle.can_place_unit(target, cell, ignore=target, mover=target,
                                                     ignore_units=observer_view)):
                    continue
                if observer_view and any(
                        occupant.player_id == actor.player_id
                        or battle.unit_can_be_selected(occupant, actor=actor)[0]
                        for destination in battle.unit_cells_at(target, cell)
                        for occupant in battle.units_at(destination, ignore=target)
                        if battle.blocks_position_for(occupant, mover=target)):
                    continue
                legal.append(cell)
        return legal

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                 *, observer_view: bool = True) -> tuple[Unit, Position]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        try:
            landing = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError) as exc:
            raise ActionError("指引须指定目标和合法落格。") from exc
        if (target not in self.targets(battle, actor)
                or landing not in self.landings(battle, actor, target,
                                                observer_view=observer_view)):
            raise ActionError("指引目标或落格当前不合法。")
        return target, landing

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not any(self.landings(battle, actor, target) for target in self.targets(battle, actor)):
            return False, "全场没有可被指引的单位及合法落格。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = [(target, self.landings(battle, actor, target))
                   for target in self.targets(battle, actor)]
        choices = [(target, cells) for target, cells in choices if cells]
        return {"cells": positions_to_dict(cell for _, cells in choices for cell in cells),
                "target_unit_ids": [target.unit_id for target, _ in choices],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_cell", "target_key": "target_unit_id",
                              "candidates": [{"id": target.unit_id, "name": target.name,
                                              "cells": positions_to_dict(cells)}
                                             for target, cells in choices]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = []
        for target in self.targets(battle, actor):
            landings = self.landings(battle, actor, target)
            if not landings:
                continue
            for cell, score in zip(landings, self._scores_for_landings(battle, actor, target, landings)):
                payload = {"type": "skill", "unit_id": actor.unit_id,
                           "skill_code": self.code, "target_unit_id": target.unit_id,
                           "x": cell.x, "y": cell.y}
                ranked.append((score, payload))
        return [payload for _, payload in sorted(ranked, key=lambda item: item[0], reverse=True)[:24]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if not _present(target):
            return -1000.0
        try:
            cell = payload_position(payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if cell not in self.landings(battle, actor, target):
            return -1000.0
        return self._scores_for_landings(battle, actor, target, [cell])[0]

    @staticmethod
    def _scores_for_landings(battle: Battle, actor: Unit, target: Unit,
                             landings: list[Position]) -> list[float]:
        opponents = [unit for unit in battle.all_units() if _present(unit)
                     and unit.player_id != target.player_id]
        before = min((battle.distance_between_units(target, unit) for unit in opponents), default=9)
        allied = target.player_id == actor.player_id
        wounded = target.current_hp < target.max_health / 2
        if allied:
            distance_weight = 14.0 if wounded else -10.0
        else:
            distance_weight = -8.0 if wounded else 14.0
        scores = []
        for cell in landings:
            after = min((battle.unit_distance_to_cell(unit, cell) for unit in opponents), default=9)
            scores.append(12.0 + (after - before) * distance_weight)
        return scores

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, landing = self.selected(battle, actor, payload, observer_view=False)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的指引落格已不合法。", source=actor)
            return
        hostile = target.player_id != actor.player_id
        if hostile:
            checked = battle.validate_target(
                actor, target, action_name=self.name, is_skill=True, is_hostile=True,
                ignore_magic_immunity=True, ignore_shield=True,
                resolve_defenses=False, record_effect_on_validation=False,
                tags={"skill", self.code},
            )
            if checked.cancelled or checked.target is not target:
                return
            if target.total_shields() > 0:
                target.consume_one_shield()
            if target.dodge_charges > 0:
                target.dodge_charges -= 1
                return
            if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=self.name):
                return
        battle.move_unit(target, landing, via_skill=True, forced=hostile,
                         allow_anywhere=True, tags={"skill", self.code, "displacement"})
        battle.record_skill_effect(target)


class MrSStoryBreakField(BattleFieldEffect):
    ignores_direct_effect_immunity = True

    def __init__(self, source_unit_id: str, command: str) -> None:
        super().__init__("Story Break", "双方暂不能使用指定指令。")
        self.source_unit_id = source_unit_id
        self.command = command

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        source = battle.units.get(self.source_unit_id)
        if not _present(source) or (active_unit is not None and active_unit.unit_id == self.source_unit_id):
            battle.remove_field_effect(self)

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if self.command == "skill" or self.command == f"skill:{skill.name}":
            return True, "Story Break 暂时禁止使用此技能。"
        return False, ""

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        return (False, "Story Break 暂时禁止普通攻击。") if self.command == "attack" else (True, "")

    def can_use_normal_move(self, battle: Battle, actor: Unit) -> tuple[bool, str]:
        return (False, "Story Break 暂时禁止普通移动。") if self.command == "move" else (True, "")


class MrSStoryBreakSkill(Skill):
    public_option_text = "直到你下次回合开始，双方均不能使用「{choice}」。"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("r159_story_break", "Story Break",
                         "每本人轮一次；宣言攻击、技能、移动或公开可见的特定主动技能名，"
                         "双方至本人下次回合开始不能使用该指令。",
                         max_uses_per_turn=1, target_mode="self")

    def on_owner_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None:
            return
        for field in list(battle.field_effects):
            if isinstance(field, MrSStoryBreakField) and field.source_unit_id == owner.unit_id:
                battle.remove_field_effect(field)

    def options(self, battle: Battle, actor: Unit) -> list[tuple[str, str]]:
        names = {skill.name for unit in battle.all_units()
                 if _present(unit) and (unit.player_id == actor.player_id
                                        or battle.unit_can_be_selected(unit, actor=actor)[0])
                 for skill in unit.action_skills() if skill.timing == "active"}
        return [("attack", "普通攻击"), ("skill", "全部技能"), ("move", "普通移动"),
                *((f"skill:{name}", f"特定技能：{name}") for name in sorted(names))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and "option_code" in payload and payload["option_code"] not in dict(self.options(battle, actor)):
            return False, "只能选择公开可见的指令或主动技能名。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": [], "target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": False,
                              "prompt": "选择双方暂时不能使用的指令。",
                              "options": [{"code": code, "label": label}
                                          for code, label in self.options(battle, actor)]}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "option_code": code}
                for code, _ in self.options(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        command = str(payload.get("option_code") or "")
        if command not in dict(self.options(battle, actor)):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        allies = [unit for unit in battle.player_units(actor.player_id) if _present(unit)]
        if command == "attack":
            return 18.0 + sum(unit.stat("attack") * 3 for unit in enemies) - sum(unit.stat("attack") * 3 for unit in allies)
        if command == "move":
            return 8.0 + sum(unit.stat("speed") for unit in enemies) - sum(unit.stat("speed") for unit in allies)
        if command == "skill":
            return 15.0 + 5.0 * (sum(len(unit.skills) for unit in enemies)
                                  - sum(len(unit.skills) for unit in allies))
        name = command.partition(":")[2]
        return 12.0 + 12.0 * (sum(skill.name == name for unit in enemies for skill in unit.action_skills())
                              - sum(skill.name == name for unit in allies for skill in unit.action_skills()))

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        command = str(payload.get("option_code") or "")
        options = dict(self.options(battle, actor))
        if command not in options:
            raise ActionError("Story Break 须选择公开可见的指令。")
        for old in list(battle.field_effects):
            if isinstance(old, MrSStoryBreakField) and old.source_unit_id == actor.unit_id:
                battle.remove_field_effect(old)
        battle.add_field_effect(MrSStoryBreakField(actor.unit_id, command), source=actor)
        battle.log_public_event(f"{actor.name} 宣告 Story Break：{options[command]}。", source=actor)
