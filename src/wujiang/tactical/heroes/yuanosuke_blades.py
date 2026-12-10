"""R214 太刀斩。猿之助: five separately budgeted blade techniques."""

from __future__ import annotations

from functools import cache
from itertools import combinations
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, QueuedAction,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, payload_direction, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.masamune import ARC_DIRECTION_CHOICES, ArcAttackTrait, arc_direction_cells
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.skill_magic_immunity import AllSkillsIgnoreMagicImmunityTrait
from wujiang.tactical.skill_damage_catalog import skill_declares_damage


DIRECTIONS = ((-1, -1), (-1, 0), (-1, 1), (0, -1),
              (0, 1), (1, -1), (1, 0), (1, 1))
ARC_CODES = {direction: code for code, direction, _ in ARC_DIRECTION_CHOICES}
ARC_DIRECTIONS = {code: direction for code, direction, _ in ARC_DIRECTION_CHOICES}


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class BladeCadence(Trait):
    """Each slash has two payment choices; enemy chains fund next-turn evade."""

    def __init__(self) -> None:
        super().__init__("五花斩术", "五斩各轮可选免费减威或付魔原威，两档合计一次；受敌连锁转为下轮免费回避。")
        self.pending_evades = 0
        self.evades_this_turn = 0

    def extra_turn_skill_use_available(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        if actor is not self.owner or actor.innate_traits_suppressed():
            return False
        return skill.code == "evasion" and self.evades_this_turn > 0

    def consume_extra_turn_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if skill.code == "evasion" and self.evades_this_turn > 0:
            self.evades_this_turn -= 1

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.evades_this_turn = self.pending_evades
        self.pending_evades = 0

    def on_action_chained(self, battle: Battle,
                          declared_action: QueuedAction, reaction: QueuedAction) -> None:
        owner = self.owner
        if owner is None or declared_action.actor_id != owner.unit_id:
            return
        if declared_action.action_type == "skill":
            code = declared_action.payload.get("skill_code")
        elif declared_action.payload.get("origin_action_type") == "skill":
            code = declared_action.payload.get("origin_skill_code")
        else:
            return
        skill = owner.skill_map().get(code)
        if skill is None or skill.timing != "active" or not skill_declares_damage(skill):
            return
        reactor = battle.units.get(reaction.actor_id)
        if reactor is None or reactor.player_id == owner.player_id:
            return
        self.pending_evades += 1
        battle.log_public_event(f"{owner.name} 的斩术被敌方连锁，下轮免费回避+1。", source=owner)


class BladeMagicPierceTrait(AllSkillsIgnoreMagicImmunityTrait):
    def __init__(self) -> None:
        super().__init__("技能无视魔免")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.source is self.owner and ctx.is_skill:
            ctx.ignore_magic_immunity = True


class YuanosukeArcAttack(ArcAttackTrait):
    score_selected_basic_attack_area = True

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return True


def _cadence(actor: Unit) -> BladeCadence | None:
    return next((trait for trait in actor.traits if isinstance(trait, BladeCadence)), None)


def _blade_power(actor: Unit, payload: dict[str, Any]) -> float:
    penalty = payload.get("declared_blade_penalty")
    if penalty is None:
        return float(payload.get("declared_blade_power", actor.stat("attack")))
    return max(0.0, actor.stat("attack") - penalty)


def _area_recipients(battle: Battle, actor: Unit, cells: list[Position]) -> list[Unit]:
    return [unit for unit in battle.effect_units_at_cells(cells, ignore=actor) if _present(unit)]


def _reaction_opportunity(actor: Unit, target: Unit, code: str, cells: list[Position],
                          *, ordinary: bool = False) -> QueuedAction:
    return QueuedAction(
        action_type="attack" if ordinary else "skill", actor_id=actor.unit_id, display_name=code, speed=1,
        payload={"skill_code": code, "target_cells_are_geometry_only": True},
        target_unit_ids=[target.unit_id], target_cells=cells, source_player_id=actor.player_id, hostile=True,
    )


class LostSkillStatus(StatusEffect):
    def __init__(self, skill_code: str, skill_name: str) -> None:
        super().__init__("玫瑰封技", f"【{skill_name}】至下次本人轮末不可用。",
                         duration=1, tick_scope="owner_turn_end")
        self.skill_code = skill_code

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, f"【{skill.name}】被玫瑰封住。") if skill.code == self.skill_code else (False, "")


class NoRecoveryStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("蔷薇禁回", "至下次本人轮末不能回血或回魔。",
                         duration=1, tick_scope="owner_turn_end")

    def on_before_heal(self, battle: Battle, ctx: HealContext) -> None:
        if ctx.target is self.owner and ctx.amount > 0:
            ctx.cancelled = True
            ctx.reason = "蔷薇斩使该单位暂时不能回复。"

    def modify_mana_gain_amount(self, amount: float) -> float:
        return 0.0 if amount > 0 else amount


class BladePaymentSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self, code: str, name: str, description: str) -> None:
        super().__init__(code, name, description, mana_cost=1,
                         max_uses_per_turn=1, target_mode="cell")

    @staticmethod
    def has_free_payment(actor: Unit) -> bool:
        return _cadence(actor) is not None and not actor.innate_traits_suppressed()

    def payment_code(self, actor: Unit, payload: dict[str, Any] | None) -> str:
        return (payload or {}).get("payment_code", "free" if self.has_free_payment(actor) else "paid")

    def payment_spent(self, battle: Battle, actor: Unit) -> bool:
        # Old battles kept free uses separate from the regular counter.
        old_free_uses = getattr(_cadence(actor), "free_used", {})
        return ((self._uses_turn_number == battle.turn_number and self.uses_this_turn >= 1)
                or old_free_uses.get(self.code) == battle.turn_number)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        payment = self.payment_code(actor, payload)
        if payment not in ("free", "paid"):
            return False, "请选择免费的减威档或付魔档。"
        if payment == "free" and not self.has_free_payment(actor):
            return False, "当前不能使用免费的减威档。"
        if self.payment_spent(battle, actor):
            return False, "该斩术本回合已使用。"
        return super().can_use(battle, actor, payload)

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self.payment_code(actor, payload) == "free" else self.mana_cost

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        if self.payment_code(actor, payload) == "free":
            return 0.0
        return super().mana_cost_for_payload(battle, actor, payload)

    def payment_options(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = []
        if not self.payment_spent(battle, actor):
            if self.has_free_payment(actor):
                choices.append({"code": "free", "label": "免费，攻−1"})
            paid = self.mana_cost_for_payload(battle, actor, {"payment_code": "paid"})
            if self.mana_payer(battle, actor).can_pay_mana(paid):
                choices.append({"code": "paid", "label": f"付{paid:g}魔，原攻"})
        return {"payment_options": choices, "free_uses_remaining": int(any(c["code"] == "free" for c in choices))}

    def payment_metadata(self, actor: Unit, payload: dict[str, Any]) -> dict[str, Any]:
        payment = self.payment_code(actor, payload)
        penalty = int(payment == "free")
        return {"payment_code": payment, "declared_blade_penalty": penalty,
                "declared_blade_power": max(0.0, actor.stat("attack") - penalty)}

    def directly_damages_on_use(self) -> bool:
        return True


class BladeSkill(BladePaymentSkill):
    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        raise NotImplementedError

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        cached = battle.payload_positions(payload, "declared_blade_cells")
        return cached or match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有合法的斩术范围。"
        if payload and "cells" in payload:
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        covered = {cell for pattern in patterns for cell in pattern}
        result = pattern_selection_preview(patterns)
        result.update({"target_unit_ids": [unit.unit_id for unit in battle.all_units()
                                           if unit is not actor and _present(unit)
                                           and not covered.isdisjoint(battle.unit_cells(unit))],
                       "secondary_cells": [], "requires_target": True,
                       **self.payment_options(battle, actor)})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return _area_recipients(battle, actor, self.chosen(battle, actor, payload))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.chosen(battle, actor, payload)
        return {"declared_blade_cells": positions_to_dict(cells),
                "declared_blade_target_ids": [unit.unit_id for unit in _area_recipients(battle, actor, cells)],
                **self.payment_metadata(actor, payload)}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        options = self.payment_options(battle, actor)["payment_options"]
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "cells": positions_to_dict(pattern), "payment_code": option["code"]}
                    for pattern in self.patterns(battle, actor) for option in options]
        return sorted(payloads, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:24]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        power = self.payment_metadata(actor, payload)["declared_blade_power"]
        cannot_evade = self.cannot_evade_for_payload(battle, actor, payload)
        ignore_immunity = self.ignores_magic_immunity_for_payload(battle, actor, payload)
        selected = set(cells)
        score = 0.0
        for target in _area_recipients(battle, actor, cells):
            if not ignore_immunity and target.magic_immunity:
                continue
            if target.total_shields() > 0:
                impact = 12.0
            elif target.dodge_charges > 0 and not cannot_evade:
                impact = 6.0
            else:
                hits = battle.unit_hit_count_for_cells(target, cells)
                damage = battle.damage_rule.calculate_damage(power + max(0, hits - 1), target.stat("defense"))
                impact = min(target.current_hp, damage) * 90.0 + (65.0 if damage >= target.current_hp else 0.0)
                evade = target.skill_map().get("evasion")
                if (not cannot_evade and target.player_id != actor.player_id and evade is not None
                        and hasattr(evade, "evade_cells") and evade.can_react_to(
                            battle, target, _reaction_opportunity(actor, target, self.code, cells))[0]
                        and any(selected.isdisjoint(battle.unit_cells_at(target, end))
                                for end in evade.evade_cells(battle, target))):
                    impact *= 0.2
            score += impact if target.player_id != actor.player_id else -1.4 * impact
        return score - self.mana_cost_for_payload(battle, actor, payload) * 12.0 - 8.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def after_hit(self, battle: Battle, actor: Unit, target: Unit) -> None:
        return None

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen(battle, actor, payload)
        selected = set(cells)
        cannot_evade = self.cannot_evade_for_payload(battle, actor, payload)
        ignore_immunity = self.ignores_magic_immunity_for_payload(battle, actor, payload)
        for unit_id in payload.get("declared_blade_target_ids", []):
            target = battle.units.get(unit_id)
            if not _present(target) or selected.isdisjoint(battle.unit_cells(target)):
                continue
            result = battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=_blade_power(actor, payload), is_skill=True,
                action_name=self.name, ignore_magic_immunity=ignore_immunity, tags={"skill", self.code},
                cannot_evade=cannot_evade, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
            ))
            if not result.cancelled and result.actual_damage > 0 and _present(target):
                self.after_hit(battle, actor, target)


class RoseCut(BladeSkill):
    def __init__(self) -> None:
        super().__init__("rose_cut", "神斩。玫瑰", "周围一周技能伤；命中者随机封一技能至下轮末。")
        self.target_mode = "self"

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        cached = battle.payload_positions(payload, "declared_blade_cells")
        if cached:
            return cached
        patterns = self.patterns(battle, actor)
        return patterns[0] if patterns else []

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["requires_target"] = False
        result.pop("selection", None)
        return result

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        body = set(battle.unit_cells(actor))
        cells = [actor.position.offset(dx, dy) for dx, dy in DIRECTIONS]
        return [[cell for cell in cells if battle.in_bounds(cell) and cell not in body]]

    def after_hit(self, battle: Battle, actor: Unit, target: Unit) -> None:
        choices = list(target.skills)
        if not choices:
            return
        index = 0 if getattr(battle, "_ai_probe_active", False) else battle.roll_die(
            len(choices), action_name="玫瑰随机封技", beneficiary_player_id=actor.player_id) - 1
        chosen = choices[index]
        target.add_status(LostSkillStatus(chosen.code, chosen.name), source=actor)
        battle.log_public_event(f"{target.name} 的【{chosen.name}】被玫瑰暂时封住。",
                                source=actor, target=target)


class ThornCut(BladeSkill):
    def __init__(self) -> None:
        super().__init__("thorn_cut", "魔斩。蔷薇", "直线四格技能伤；命中者至下轮末不能回复。")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        return [[cell for step in range(1, 5)
                 if battle.in_bounds(cell := actor.position.offset(dx * step, dy * step))]
                for dx, dy in DIRECTIONS]

    def after_hit(self, battle: Battle, actor: Unit, target: Unit) -> None:
        target.add_status(NoRecoveryStatus(), source=actor)
        battle.log_public_event(f"{target.name} 被蔷薇暂时禁止回复。", source=actor, target=target)


class LilyCut(BladeSkill):
    def __init__(self) -> None:
        super().__init__("lily_cut", "天斩。百合", "选2×2技能伤；使用后公开随机回魔1或回血1/4。")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 2, 2)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = super().ai_payload_value(battle, actor, payload)
        cost = self.mana_cost_for_payload(battle, actor, payload)
        hp = min(0.25, max(0.0, actor.max_health - actor.current_hp))
        mana = min(1.0, max(0.0, actor.max_mana() - actor.current_mana + cost))
        return value + hp * 150.0 + mana * 9.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        mana = True if getattr(battle, "_ai_probe_active", False) else battle.roll_chance(
            0.5, action_name="百合随机回复", beneficiary_player_id=actor.player_id)
        if mana:
            gained = actor.gain_mana(1)
            battle.log_public_event(f"{actor.name} 的百合回复魔 {gained:g}。", source=actor)
        else:
            before = actor.current_hp
            battle.heal(HealContext(source=actor, target=actor, amount=0.25, action_name="百合回复生命"))
            battle.log_public_event(f"{actor.name} 的百合回复生命 {actor.current_hp - before:g}。", source=actor)


class BellflowerCut(BladeSkill):
    def __init__(self) -> None:
        super().__init__("bellflower_cut", "地斩。铃兰", "任选范内三格技能伤，不可回避。")

    def legal_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        body = set(battle.unit_cells(actor))
        return [cell for cell in battle.cells_within_distance(actor, actor.targeting_range())
                if cell not in body]

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [list(group) for group in combinations(self.legal_cells(battle, actor), 3)]

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        cached = battle.payload_positions(payload, "declared_blade_cells")
        if cached:
            return cached
        selected = battle.payload_positions(payload, "cells")
        legal = set(self.legal_cells(battle, actor))
        if len(selected) != 3 or len(set(selected)) != 3 or not set(selected) <= legal:
            raise ActionError("铃兰需要从范内选择三个不同格。")
        return selected

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = BladePaymentSkill.can_use(self, battle, actor, payload)
        if not ok:
            return ok, reason
        if len(self.legal_cells(battle, actor)) < 3:
            return False, "范内不足三个合法格。"
        if payload and "cells" in payload:
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.legal_cells(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in _area_recipients(battle, actor, cells)],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 3, "patterns": []},
                **self.payment_options(battle, actor)}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        legal = self.legal_cells(battle, actor)
        enemy_cells = [cell for cell in legal if any(
            cell in battle.unit_cells(unit) for unit in battle.enemy_units(actor.player_id) if _present(unit))]
        if not enemy_cells:
            return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "cells": positions_to_dict(legal[:3])}] if len(legal) >= 3 else []
        patterns = set()
        for count in range(1, min(3, len(enemy_cells)) + 1):
            for targets in combinations(enemy_cells[:9], count):
                filler = [cell for cell in legal if cell not in targets][:3 - count]
                patterns.add(tuple(sorted((*targets, *filler), key=lambda cell: (cell.y, cell.x))))
        options = self.payment_options(battle, actor)["payment_options"]
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "cells": positions_to_dict(cells), "payment_code": option["code"]}
                    for cells in patterns for option in options]
        return sorted(payloads, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:24]

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True


def _wind_area(battle: Battle, actor: Unit, landing: Position, dx: int, dy: int) -> list[Position]:
    if any(isinstance(trait, ArcAttackTrait) for trait in actor.iter_components()):
        cells = arc_direction_cells(landing, ARC_CODES[(dx, dy)])
    else:
        cells = [landing.offset(dx, dy)] if actor.targeting_range() >= 1 else []
    return [cell for cell in cells if battle.in_bounds(cell)]


def _wind_segment(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    if not _present(actor):
        return
    if actor.cannot_attack:
        actor.notify_basic_attack_finished(battle, queued.payload, [], missed=True)
        return
    power = _blade_power(actor, queued.payload)
    payload = {**queued.payload, "attack_power_override": power, "area_attack": True,
               "attack_cells": positions_to_dict(queued.target_cells), "queued_resolution": True}
    def strike_area() -> list[DamageContext]:
        damage = []
        for target in _area_recipients(battle, actor, queued.target_cells):
            result = battle.resolve_attack_damage(
                actor, target, action_name="妖斩。风魔", tags={"attack", "area_attack", "wind_demon_cut"},
                payload=payload,
            )
            if result is not None:
                damage.append(result)
        return damage

    damage = battle.resolve_from_declared_origin(actor, queued.payload, strike_area)
    actor.notify_basic_attack_finished(battle, payload, damage, missed=not damage)


class WindDemonCut(BladePaymentSkill):
    is_displacement_skill = True
    resolves_from_current_position = True

    def __init__(self) -> None:
        super().__init__("wind_demon_cut", "妖斩。风魔",
                         "按合法路径移动整4格，再选一个方向作两次独立可连锁的普攻。")

    def routes(self, battle: Battle, actor: Unit) -> dict[Position, list[Position]]:
        if actor.position is None or actor.cannot_move:
            return {}
        origin = actor.position
        result: dict[Position, list[Position]] = {}
        # Retain a straight route when it is legal, including old end-only commands.
        for dx, dy in DIRECTIONS:
            end = origin.offset(dx * 4, dy * 4)
            try:
                if battle.can_place_unit(actor, end, ignore=actor, mover=actor):
                    result[end] = battle.find_path(actor, end, max_distance=4, exact_distance=4,
                                                   straight_only=True, use_movement_cost=True)[1:]
            except ActionError:
                pass
        through_units = battle.unit_passes_through_units(actor)

        @cache
        def steps_from(cell: Position, final: bool) -> tuple[Position, ...]:
            return tuple(candidate for candidate in battle.neighbors(cell)
                         if battle.terrain_step_allowed(actor, cell, candidate)
                         and battle.can_traverse_position(actor, candidate, ignore_units=through_units and not final)
                         and battle.normal_movement_step_cost(actor, cell, candidate) == 1
                         and (not final or battle.can_place_unit(actor, candidate, ignore=actor, mover=actor)))

        paths = {origin: []}
        for step in range(4):
            next_paths: dict[Position, list[Position]] = {}
            for previous, path in paths.items():
                for cell in steps_from(previous, final=step == 3):
                    next_paths.setdefault(cell, [*path, cell])
            paths = next_paths
        for end, path in paths.items():
            result.setdefault(end, path)
        return result

    def route(self, battle: Battle, actor: Unit, end: Position, payload: dict[str, Any]) -> list[Position]:
        if (actor.position is None or actor.cannot_move
                or not battle.can_place_unit(actor, end, ignore=actor, mover=actor)):
            raise ActionError("所选风魔落格不合法。")
        if "path" in payload:
            steps = battle.payload_positions(payload, "path")
            if len(steps) != 4 or steps[-1] != end:
                raise ActionError("风魔路线必须逐格走满四步到达落格。")
            return battle.explicit_path(actor, steps, max_distance=4, exact_distance=4, use_movement_cost=True)[1:]
        route = self.routes(battle, actor).get(end)
        if route is None:
            raise ActionError("没有能走满四步到达所选落格的风魔路线。")
        return route

    @staticmethod
    def heading(payload: dict[str, Any], route: list[Position]) -> tuple[int, int]:
        if "choice_code" in payload:
            heading = ARC_DIRECTIONS.get(str(payload["choice_code"]))
            if heading is None:
                raise ActionError("请选择一个合法的风魔攻击方向。")
            return heading
        if "direction" in payload or "dx" in payload:
            return payload_direction(payload)
        # Saved actions from before the direction selector follow their last step.
        return route[-1].x - route[-2].x, route[-1].y - route[-2].y

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("x") is not None:
            try:
                end = Position(int(payload["x"]), int(payload["y"]))
                self.heading(payload, self.route(battle, actor, end, payload))
            except (ActionError, KeyError, TypeError, ValueError) as exc:
                return False, str(exc)
            return True, ""
        return (True, "") if self.routes(battle, actor) else (False, "没有可走满四步的风魔路线。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        routes = self.routes(battle, actor)
        hit_cells = set()
        destinations = []
        for end in routes:
            for code, (dx, dy), _ in ARC_DIRECTION_CHOICES:
                cells = _wind_area(battle, actor, end, dx, dy)
                if cells:
                    hit_cells.update(cells)
                    destinations.append({"landing": end.to_dict(), "choice_code": code,
                                         "destination_cells": positions_to_dict(cells)})
        return {"cells": positions_to_dict(routes),
                "target_unit_ids": [unit.unit_id for unit in battle.all_units() if unit is not actor
                                    and _present(unit) and not hit_cells.isdisjoint(battle.unit_cells(unit))],
                "secondary_cells": positions_to_dict(sorted(hit_cells, key=lambda cell: (cell.y, cell.x))),
                "requires_target": True, "direction_destinations": destinations,
                "selection": {"mode": "cell_direction", "prompt": "选择落格，再选两击共同的方向。",
                              "directions": [{"code": code, "label": label}
                                             for code, _, label in ARC_DIRECTION_CHOICES]},
                **self.payment_options(battle, actor)}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [Position(int(payload["x"]), int(payload["y"]))] if payload.get("x") is not None else []

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        if not cells:
            raise ActionError("请选择风魔落格。")
        route = self.route(battle, actor, cells[0], payload)
        return {"declared_wind_path": positions_to_dict(route), "choice_code": ARC_CODES[self.heading(payload, route)],
                **self.payment_metadata(actor, payload)}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        options = self.payment_options(battle, actor)["payment_options"]
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "x": end.x, "y": end.y, "path": positions_to_dict(route),
                     "choice_code": code, "payment_code": option["code"]}
                    for end, route in self.routes(battle, actor).items()
                    for code, _, _ in ARC_DIRECTION_CHOICES for option in options]
        return sorted(payloads, key=lambda payload: self.ai_payload_value(battle, actor, payload), reverse=True)

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        if not cells or actor.cannot_attack:
            return -1000.0
        end = cells[0]
        try:
            route = [] if "choice_code" in payload or "direction" in payload or "dx" in payload else self.route(
                battle, actor, end, payload)
            dx, dy = self.heading(payload, route)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        hit = _wind_area(battle, actor, end, dx, dy)
        power = self.payment_metadata(actor, payload)["declared_blade_power"]
        value = 0.0
        for target in _area_recipients(battle, actor, hit):
            if target.physical_immunity:
                continue
            enemy = target.player_id != actor.player_id
            shields = target.total_shields()
            protection = target.skill_map().get("protection")
            if (enemy and protection is not None and protection.can_react_to(
                    battle, target, _reaction_opportunity(actor, target, self.code, hit, ordinary=True))[0]):
                shields += 2
            hits = battle.unit_hit_count_for_cells(target, hit)
            damage = max(0, 2 - shields - target.dodge_charges) * battle.damage_rule.calculate_damage(
                power + max(0, hits - 1), target.stat("defense"))
            effect = min(shields, 2) * 8.0 + min(target.current_hp, damage) * 90.0
            if damage >= target.current_hp:
                effect += 65.0
            value += effect if enemy else -1.4 * effect
        return value - self.mana_cost_for_payload(battle, actor, payload) * 12.0 - 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        declared_source = battle.declared_source_position(payload)
        if not cells or (declared_source is not None and actor.position != declared_source):
            return
        try:
            frozen = battle.payload_positions(payload, "declared_wind_path")
            route = self.route(battle, actor, cells[0], {"path": positions_to_dict(frozen)} if frozen else payload)
            dx, dy = self.heading(payload, route)
            movement = battle.move_unit(actor, route[-1], via_skill=True, max_distance=4, exact_distance=4,
                                        path=route, tags={self.code})
        except ActionError:
            battle.log_public_event("妖斩。风魔的原路线已无法通过。", source=actor)
            return
        if movement.cancelled or actor.position != route[-1]:
            return
        hit = _wind_area(battle, actor, actor.position, dx, dy)
        targets = _area_recipients(battle, actor, hit)
        frozen_payment = {key: payload[key] for key in ("declared_blade_power", "declared_blade_penalty") if key in payload}
        for index in (1, 2):
            attack = battle.build_skill_effect_action(
                actor=actor, display_name=f"妖斩。风魔第{index}击",
                effect_code="wind_demon_segment", effect_resolver=_wind_segment,
                target_units=targets, target_cells=hit, include_cell_units=False,
                payload={**frozen_payment, "type": "attack", "unit_id": actor.unit_id,
                         "attack_cost": 0, "movement_followup_attack": True, "origin_skill_code": self.code,
                         "origin_action_type": "skill", "refresh_cell_targets": "others", "area_attack": True},
                segment_index=index, segment_count=2,
            )
            attack.action_type = "attack"
            battle.queue_followup_action(attack)
