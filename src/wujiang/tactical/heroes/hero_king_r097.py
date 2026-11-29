"""R097's source-confirmed sword form and mana-point armor."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, QueuedAction,
    Skill, StatusEffect, Unit,
)
from wujiang.tactical.heroes.ai_candidate_plan import TargetDestinationCandidates
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import payload_position, positions_to_dict
from wujiang.tactical.heroes.mechanics.mana_point_cost import ManaPointCostSkill
from wujiang.tactical.heroes.mechanics.masamune import ARC_DIRECTION_CHOICES, ArcAttackTrait


def _visible_enemies(battle: Battle, actor: Unit) -> list[Unit]:
    return [unit for unit in battle.enemy_units(actor.player_id)
            if unit.alive and not unit.banished and unit.position is not None
            and battle.unit_can_be_selected(unit, actor=actor)[0]]


class HeroKingSwordChant(Skill):
    """Own the permanent form and its once-per-basic-attack resource gain."""

    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hero_king_sword_chant", "剑之咏叹调",
                         "大招：永久转剑士、范设1，破坏自己的王之座并失去该技能；之后每次普攻结束血+1/4、魔力点+1。",
                         max_uses_per_battle=1, target_mode="self")
        self.transformed = False

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (False, "已经转为剑士。") if actor.role == "剑士" else (True, "")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: AISkillScoreContext) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.role != "法师" or self.transformed:
            return -1000.0
        enemies = _visible_enemies(battle, actor)
        if not enemies:
            return -1000.0
        nearest = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        own_throne = any(unit.alive and unit.summoner_id == actor.unit_id
                         and unit.name == "王之座" for unit in battle.all_units())
        score = 58.0 - nearest * 12.0 + (actor.max_health - actor.current_hp) * 8.0
        return score - (35.0 if own_throne else 0.0)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for throne in list(battle.all_units()):
            if (throne.alive and throne.summoner_id == actor.unit_id
                    and throne.name == "王之座"):
                throne.alive = False
                battle.remove_unit(throne)
        actor.skills = [skill for skill in actor.skills if skill.code != "hero_king_throne"]
        actor.role = "剑士"
        actor.base_stats = replace(actor.base_stats, attack_range=1)
        self.transformed = True
        battle.log_public_event(f"{actor.name} 发动剑之咏叹调，成为范1剑士。", source=actor)

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        if not self.transformed or actor is not self.owner or not actor.alive:
            return
        battle.heal(HealContext(source=actor, target=actor, amount=0.25,
                                action_name="剑之咏叹调"))
        gained = actor.gain_mana_points(1)
        if gained:
            battle.log_public_event(f"{actor.name} 普攻后魔力点+{gained:g}。", source=actor)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["transformed"] = self.transformed
        return data


class AriaArmorStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("咏叹之铠", "所有生命伤害−3，到0；直到下个本人回合结束。",
                         duration=2, tick_scope="owner_turn_end")

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and ctx.raw_damage is not None and ctx.raw_damage > 0:
            ctx.raw_damage = max(0.0, ctx.raw_damage - 3.0)


class AriaArmorSkill(ManaPointCostSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hero_king_aria_armor", "咏叹之铠",
                         "剑士费1魔力点；直到下个本人回合结束，所有生命伤害−3到0；不能叠加。",
                         mana_point_cost=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.role != "剑士":
            return False, "只有剑士形态可使用咏叹之铠。"
        if actor.has_status("咏叹之铠"):
            return False, "咏叹之铠不能叠加。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: AISkillScoreContext) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.role != "剑士" or actor.has_status("咏叹之铠") or actor.mana_points < 1:
            return -1000.0
        enemies = _visible_enemies(battle, actor)
        if not enemies:
            return -1000.0
        threat = sum(battle.distance_between_units(actor, enemy)
                     <= enemy.normal_move_distance() + enemy.targeting_range()
                     for enemy in enemies)
        return 18.0 + threat * 18.0 if threat else -1000.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(AriaArmorStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 使用咏叹之铠，下个本人回合结束前生命伤害−3。",
                                source=actor)


class HeroKingXDash(TargetDestinationCandidates, ManaPointCostSkill):
    """Spend one point to teleport beside a visible enemy, without hitting it."""

    ai_destination_fields = ("dest_x", "dest_y")
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_unit_is_anchor = True
    target_cells_are_geometry_only = True
    requires_direct_unit_target_line = False
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("hero_king_x_dash", "X神速",
                         "剑士费1魔力点；选择场上可见敌方单位并瞬移到其周围合法格。",
                         mana_point_cost=1, target_mode="unit")

    def choices(self, battle: Battle, actor: Unit) -> dict[str, list[Position]]:
        if actor.position is None or actor.cannot_move:
            return {}
        choices: dict[str, list[Position]] = {}
        for target in _visible_enemies(battle, actor):
            body = set(battle.unit_cells(target))
            landings = sorted({cell for origin in body for cell in battle.neighbors(origin)
                               if cell not in body
                               and battle.can_place_unit(actor, cell, ignore=actor, mover=actor)},
                              key=lambda cell: (cell.y, cell.x))
            if landings:
                choices[target.unit_id] = landings
        return choices

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Unit, Position]:
        target_id = str(payload.get("target_unit_id") or "")
        choices = self.choices(battle, actor)
        if target_id not in choices:
            raise ActionError("X神速须选择有合法周围落格的可见敌方单位。")
        landing = payload_position(payload, "dest_x", "dest_y")
        if landing not in choices[target_id]:
            raise ActionError("X神速须选择目标周围的合法落格。")
        return battle.units[target_id], landing

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.role != "剑士":
            return False, "只有剑士形态可使用X神速。"
        if not self.choices(battle, actor):
            return False, "没有可见敌方单位周围的合法落格。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError, KeyError) as exc:
                return False, str(exc)
        return True, ""

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        target, landing = self.selected(battle, actor, payload)
        return {"x_dash_anchor_id": target.unit_id, "x_dash_landing": landing.to_dict()}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return []

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.choices(battle, actor)
        return {"cells": positions_to_dict(cell for target_id in choices
                                            for cell in battle.unit_cells(battle.units[target_id])),
                "target_unit_ids": list(choices), "secondary_cells": [], "requires_target": True,
                "destinations_by_target": {target_id: positions_to_dict(cells)
                                           for target_id, cells in choices.items()},
                "selection": {"mode": "unit_then_destination",
                              "cell_prompt": "先选敌方单位，再选其周围的合法落格。"}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target_id, "dest_x": cell.x, "dest_y": cell.y}
                for target_id, cells in self.choices(battle, actor).items() for cell in cells]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target, landing = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError, KeyError):
            return -1000.0
        if actor.position is None:
            return -1000.0
        before = battle.distance_between_units(actor, target)
        after = min(landing.distance_to(cell) for cell in battle.unit_cells(target))
        if before <= 1:
            return -1000.0
        return ((before - after) * 6.0
                + (36.0 if actor.normal_move_actions_used and actor.attacks_used == 0
                   else 12.0 if actor.attacks_used == 0 else 0.0) - 18.0)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target_id = str(payload.get("x_dash_anchor_id") or payload.get("target_unit_id") or "")
        target = battle.units.get(target_id)
        raw = payload.get("x_dash_landing") or {}
        landing = Position(int(raw["x"]), int(raw["y"])) if raw else None
        choices = self.choices(battle, actor)
        if (target is None or landing is None or target_id not in choices
                or landing not in choices[target_id]):
            battle.log_public_event(f"{actor.name} 的X神速落格已经失效。", source=actor)
            return
        battle.move_unit(actor, landing, via_skill=True, allow_anywhere=True,
                         tags={self.code})
        battle.log_public_event(f"{actor.name} 以X神速瞬移至敌人周围。", source=actor)


class HeroKingXSlashStatus(StatusEffect):
    """One-turn arc shape and a later piercing attack earned from an enemy chain."""

    def __init__(self) -> None:
        super().__init__("X斩击", "本轮总普攻次数2且弧形攻击；普攻被敌方技能连锁后，下一次普攻破魔。")
        self.arc = ArcAttackTrait()
        self.piercing_charges = 0
        self.chained_attack_ids: set[str] = set()

    def bind(self, owner: Unit) -> "HeroKingXSlashStatus":
        super().bind(owner)
        self.arc.bind(owner)
        return self

    def provided_components(self) -> list[ArcAttackTrait]:
        return [self.arc]

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        if actor is not self.owner or not actor.alive or actor.position is None:
            return None
        listed = _visible_enemies(battle, actor)
        ranked: list[tuple[float, dict[str, Any]]] = []
        for code, _, _ in ARC_DIRECTION_CHOICES:
            targets = [target for target in listed
                       if self.arc.valid_target_cells(battle, actor, target, code)
                       and battle.attack_target_allowed(actor, target,
                                                        payload={"choice_code": code})[0]]
            if not targets:
                continue
            value = sum(min(target.current_hp,
                            battle.damage_rule.calculate_damage(actor.stat("attack"),
                                                               target.stat("defense")))
                        * 100.0 - 18.0 * target.total_shields()
                        for target in targets)
            primary = max(targets, key=lambda target: (
                battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
                - 0.2 * target.total_shields()))
            cell = self.arc.valid_target_cells(battle, actor, primary, code)[0]
            payload = {"type": "attack", "unit_id": actor.unit_id,
                       "target_unit_id": primary.unit_id, "choice_code": code,
                       "x": cell.x, "y": cell.y}
            ranked.append((value, payload))
        return max(ranked, key=lambda item: item[0])[1] if ranked else None

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return 2

    def on_owner_action_declared(self, battle: Battle, action_type: str,
                                 payload: dict[str, Any]) -> None:
        if action_type == "attack":
            # Freeze eligibility before reactions. A chain on this declaration
            # funds the following attack, never the attack being chained.
            payload["hero_king_pierce_declared"] = self.piercing_charges > 0

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        declared = (payload or {}).get("hero_king_pierce_declared")
        piercing = self.piercing_charges > 0 if declared is None else bool(declared)
        return ({"ignore_shield": True, "hero_king_pierce": True,
                 "attack_tags": ["hero_king_x_slash_pierce"]}
                if actor is self.owner and piercing else {})

    def on_action_chained(self, battle: Battle, declared_action: QueuedAction,
                          reaction: QueuedAction) -> None:
        owner = self.owner
        if (owner is None or declared_action.actor_id != owner.unit_id
                or declared_action.action_type != "attack"
                or reaction.action_type != "reaction_skill"
                or reaction.source_player_id == owner.player_id):
            return
        action_id = str(declared_action.payload.get("declaration_id") or id(declared_action))
        if action_id in self.chained_attack_ids:
            return
        self.chained_attack_ids.add(action_id)
        self.piercing_charges += 1
        battle.log_public_event(f"{owner.name} 的普攻被敌方技能连锁，下一次普攻破魔。",
                                source=owner)

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        if actor is self.owner and payload.get("hero_king_pierce_declared"):
            self.piercing_charges = max(0, self.piercing_charges - 1)

    def on_owner_turn_end(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.remove_status(self, battle)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["piercing_charges"] = self.piercing_charges
        return data


class HeroKingXSlash(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hero_king_x_slash", "X斩击",
                         "剑士每3本人轮一次；本轮总普攻次数2且弧形攻击；被敌方技能连锁后下一次普攻破魔。",
                         cooldown_turns=3, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.role != "剑士":
            return False, "只有剑士形态可使用X斩击。"
        if actor.has_status("X斩击"):
            return False, "本回合已经使用X斩击。"
        if actor.attacks_used >= 2:
            return False, "本回合的两次普攻机会已用完。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: AISkillScoreContext) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.role != "剑士" or actor.has_status("X斩击") or actor.attacks_used >= 2:
            return -1000.0
        enemies = _visible_enemies(battle, actor)
        near = sum(battle.distance_between_units(actor, enemy) <= 1 for enemy in enemies)
        return 20.0 + 22.0 * near - actor.attacks_used * 12.0 if near else -1000.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.add_status(HeroKingXSlashStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 使用X斩击，本轮可弧形普攻两次。", source=actor)
