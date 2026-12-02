"""R078 Soul Manipulator: bounded temporary control and stealth tradeoff."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HeroUnit, MoveContext, Position,
    QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import StealthSkill, payload_target_unit, positions_to_dict


class SoulControlStatus(StatusEffect):
    def __init__(self, caster: Unit, target: Unit) -> None:
        super().__init__("操纵", "原行动槽不变；三个本人进攻轮内改方，只能在操纵者周围9×9行动且不受当前己方伤害。",
                         duration=3, tick_scope="owner_turn_end")
        self.caster_id = caster.unit_id
        self.last_center = caster.position
        self.original_control = (
            target.player_id, getattr(target, "controller_hero_id", None),
            getattr(target, "owner_seat_id", None), getattr(target, "preserved_turn_slot_id", None),
        )
        self.granted_control = (caster.player_id, caster.unit_id)

    def center(self, battle: Battle) -> Position | None:
        caster = battle.units.get(self.caster_id)
        if caster is not None and caster.alive and not caster.banished and caster.position is not None:
            self.last_center = caster.position
        return self.last_center

    def inside(self, battle: Battle, cell: Position) -> bool:
        center = self.center(battle)
        return center is not None and abs(cell.x - center.x) <= 4 and abs(cell.y - center.y) <= 4

    def normal_move_destination_allowed(self, battle: Battle, actor: Unit,
                                        destination: Position) -> bool:
        return actor is not self.owner or all(
            self.inside(battle, cell) for cell in battle.unit_cells_at(actor, destination))

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if (ctx.unit is self.owner and not ctx.forced
                and not all(self.inside(battle, cell)
                            for cell in battle.unit_cells_at(ctx.unit, ctx.end))):
            ctx.cancelled = True
            ctx.reason = f"{ctx.unit.name} 受操纵，只能在操纵者周围9×9内主动位移。"

    def can_attack_target_with_payload(self, battle: Battle, actor: Unit,
                                       target: Unit,
                                       payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        if actor is not self.owner or any(self.inside(battle, cell) for cell in battle.unit_cells(target)):
            return True, ""
        return False, "受操纵的普攻目标必须在操纵者周围9×9内。"

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and (actor.position is None or not self.inside(battle, actor.position)):
            return True, "受操纵的单位在9×9外不能主动施技。"
        return False, ""

    def blocks_skill_payload(self, battle: Battle, actor: Unit, skill: Skill,
                             payload: dict[str, Any] | None) -> tuple[bool, str]:
        if actor is not self.owner:
            return False, ""
        if not payload and skill.target_mode not in {"self", "none"}:
            return False, ""
        payload = payload or {}
        try:
            cells = list(skill.get_target_cells_for_payload(battle, actor, payload))
        except (ActionError, KeyError, TypeError, ValueError):
            cells = []
        if not cells and payload.get("target_unit_id"):
            target = battle.units.get(str(payload["target_unit_id"]))
            cells = battle.unit_cells(target) if target is not None else []
        if not cells and payload.get("x") is not None and payload.get("y") is not None:
            cells = [Position(int(payload["x"]), int(payload["y"]))]
        if any(not self.inside(battle, cell) for cell in cells):
            return True, "受操纵的技能目标须全部在操纵者周围9×9内。"
        return False, ""

    def modify_skill_action_entry(self, battle: Battle, actor: Unit,
                                  skill: Skill, entry: dict[str, Any]) -> None:
        if actor is not self.owner:
            return
        preview = entry.get("preview") or {}
        def in_area(raw: dict[str, Any]) -> bool:
            try:
                return self.inside(battle, Position(int(raw["x"]), int(raw["y"])))
            except (KeyError, TypeError, ValueError):
                return False
        for key in ("cells", "secondary_cells"):
            if isinstance(preview.get(key), list):
                preview[key] = [cell for cell in preview[key]
                                if isinstance(cell, dict) and in_area(cell)]
        if skill.target_mode in {"ally", "enemy", "unit"}:
            legal_ids = {unit_id for unit_id in preview.get("target_unit_ids", [])
                         if (target := battle.units.get(str(unit_id))) is not None
                         and all(self.inside(battle, cell) for cell in battle.unit_cells(target))}
            preview["target_unit_ids"] = [unit_id for unit_id in preview.get("target_unit_ids", [])
                                          if unit_id in legal_ids]
            if not legal_ids:
                entry["available"] = False
            by_target = preview.get("destinations_by_target")
            if isinstance(by_target, dict):
                preview["destinations_by_target"] = {
                    key: [cell for cell in cells if isinstance(cell, dict) and in_area(cell)]
                    for key, cells in by_target.items() if key in legal_ids and isinstance(cells, list)
                }
        selection = preview.get("selection")
        if isinstance(selection, dict) and isinstance(selection.get("patterns"), list):
            selection["patterns"] = [pattern for pattern in selection["patterns"]
                                     if isinstance(pattern, list) and all(
                                         isinstance(cell, dict) and in_area(cell) for cell in pattern)]
            if not selection["patterns"]:
                entry["available"] = False
        if not entry.get("available") and skill.target_mode in {"self", "none"}:
            preview["cells"] = []

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.target is self.owner and ctx.source is not None
                and ctx.source.player_id == self.owner.player_id):
            ctx.cancelled = True
            ctx.reason = f"{self.owner.name} 受操纵期间不受到当前己方来源的伤害。"

    def on_removed(self, battle: Battle) -> None:
        target = self.owner
        if target is None or not target.alive:
            return
        granted_player, granted_controller = self.granted_control
        if (target.player_id != granted_player
                or getattr(target, "controller_hero_id", None) != granted_controller):
            return  # A later independent control effect has superseded this one.
        target.player_id, target.controller_hero_id, target.owner_seat_id, target.preserved_turn_slot_id = self.original_control
        battle.log_public_event(f"{target.name} 的操纵结束，回到原所属方。", target=target)


class SoulControlSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("soul_control", "操纵",
                         "费1魔，控制范内敌方武将三个本人轮，保留原回合槽并限制在操纵者周围9×9行动；回避连锁真正躲开则退魔。",
                         mana_cost=1, target_mode="enemy")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if isinstance(unit, HeroUnit) and not unit.is_summon and not unit.is_clone
                and unit.alive and not unit.banished and unit.position is not None
                and battle.distance_between_units(actor, unit) <= self.direct_unit_target_range(battle, actor)
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范内没有可操纵的敌方武将。"
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                target.unit_id for target in targets}:
            return False, "操纵只能选择范内敌方武将本体。"
        return True, ""

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        payer = self.mana_payer(battle, actor)
        before = payer.current_mana
        super().prepay_resources(battle, actor, payload)
        if payload is not None:
            payload["soul_control_payer_id"] = payer.unit_id
            payload["soul_control_paid_mana"] = max(0.0, before - payer.current_mana)

    def on_reaction_resolved(self, battle: Battle, declared_action: QueuedAction,
                             reaction: QueuedAction) -> None:
        if (reaction.payload.get("action_code") != "evasion"
                or reaction.actor_id != declared_action.payload.get("target_unit_id")):
            return
        target = battle.units.get(reaction.actor_id)
        if target is not None and not set(battle.unit_cells(target)).intersection(declared_action.target_cells):
            declared_action.payload["soul_control_evaded"] = True

    def on_target_missed(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not payload.get("soul_control_evaded") or payload.get("soul_control_refunded"):
            return
        payer = battle.units.get(str(payload.get("soul_control_payer_id") or actor.unit_id))
        if payer is not None:
            paid = float(payload.get("soul_control_paid_mana") or 0)
            restored = payer.gain_mana(paid)
            battle.log_public_event(f"{actor.name} 的操纵被回避，返还 {restored:g} 魔。", source=actor)
        payload["soul_control_refunded"] = True

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        if target not in self.targets(battle, actor):
            raise ActionError("操纵目标已不再是范内可见敌方武将。")
        result = battle.validate_target(actor, target, action_name=self.name,
                                        is_skill=True, is_hostile=True)
        recipient = result.target
        if result.cancelled or recipient is not target or recipient.skill_non_damage_effects_blocked():
            return
        old = target.get_status("操纵")
        if isinstance(old, SoulControlStatus):
            target.remove_status(old, battle)
        status = SoulControlStatus(actor, target)
        target.add_status(status, source=actor)
        if status not in target.statuses:
            return
        battle.transfer_unit_control(target, actor)
        status.granted_control = (target.player_id, getattr(target, "controller_hero_id", None))
        battle.record_skill_effect(target)
        battle.log_public_event(f"{actor.name} 操纵了 {target.name}，原回合槽保留三个本人轮。",
                                source=actor, target=target)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target is None:
            return -1000.0
        if target.magic_immunity:
            return -1000.0
        pressure = target.stat("attack") * 28.0 + target.targeting_range() * 7.0
        ready_skills = sum(1 for skill in target.action_skills()
                           if skill.is_active and skill.cooldown_remaining <= 0)
        control = (pressure + ready_skills * 15.0) * 1.8
        defenses = target.total_shields() * 35.0 + target.dodge_charges * 15.0
        return control - defenses - 28.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class SoulStealthSuppressionTrait(Trait):
    def __init__(self) -> None:
        super().__init__("隐身时特性无效", "隐身期间本体固有特性失效，包括自然回魔。")

    def mark_stealth(self, actor: Unit) -> None:
        status = actor.get_status("隐身")
        if status is not None:
            status.suppresses_innate_traits = True


class SoulStealthSkill(StealthSkill):
    ai_can_hide_before_passing = StealthSkill.next_enemy_basic_attack_is_lethal

    def apply_to_self(self, battle: Battle, actor: HeroUnit) -> None:
        super().apply_to_self(battle, actor)
        for trait in actor.traits:
            if isinstance(trait, SoulStealthSuppressionTrait):
                trait.mark_stealth(actor)
                break
