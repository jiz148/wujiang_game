"""R217 Joe: short range dispel and one captured friendly active skill."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from typing import Any, Iterator

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleComponent, DamageContext, Position, Skill, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.ai_candidate_plan import SkillCandidatePlan
from wujiang.tactical.heroes.ai_policy import AISkillCandidateContext, AISkillScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.mechanics.dragon_breath import RemoteDragonBreathSkill
from wujiang.tactical.heroes.mechanics.mimic import MimicSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import (
    damage_followup_effect_applies, remote_rectangle_patterns,
)
from wujiang.tactical.skill_damage_catalog import skill_declares_damage


def _damage_priority(target: Unit, damage: float) -> float:
    if damage <= 0:
        return 0.0
    return min(target.current_hp, damage) * 100 + 90 * (damage >= target.current_hp)


class JoeAIPolicy(HeroAIPolicy):
    def _fan_windows(self, battle: Battle, actor: Unit, power: float):
        fan = actor.skill_map().get("joe_feather_fan")
        if fan is None or not fan.can_use(battle, actor)[0]:
            return []
        targets = []
        for unit in battle.all_units():
            if (unit is actor or unit.magic_immunity or not battle.unit_can_be_selected(unit, actor=actor)[0]
                    or not unit.alive or unit.banished or unit.position is None):
                continue
            friendly = unit.player_id == actor.player_id
            damage = 0 if unit.dodge_charges else battle.damage_rule.calculate_damage(power, unit.stat("defense"))
            score = _damage_priority(unit, damage) * (-1.3 if friendly else 1)
            if not unit.dodge_charges and not unit.skill_non_damage_effects_blocked():
                score += sum(15 * (1 if status.is_negative_for(battle, unit) == friendly else -1)
                             for status in unit.statuses if status.duration is not None)
            if score:
                targets.append((battle.unit_cells(unit), score))

        windows = []
        for left in range(1 - 7, battle.width):
            x0, x1 = max(0, left), min(battle.width - 1, left + 6)
            for top in range(1 - 7, battle.height):
                y0, y1 = max(0, top), min(battle.height - 1, top + 6)
                score = sum(value for body, value in targets
                            if any(x0 <= cell.x <= x1 and y0 <= cell.y <= y1 for cell in body))
                if score > 0:
                    windows.append((score, x0, x1, y0, y1))
        return sorted(windows, reverse=True)

    def normal_move_shortlist(self, battle: Battle, actor: Unit, cells: list[Position]):
        from wujiang.tactical.rooms.ai_move_candidates import NormalMoveShortlist, normal_move_details
        from wujiang.tactical.rooms.ai_targets import living_hostile_combatants

        if not actor.has_flying:
            return NormalMoveShortlist(tuple(cells), None, None)
        power, reach = actor.stat("attack"), actor.targeting_range()
        attack_targets = []
        if not actor.cannot_attack and actor.attacks_used < actor.attack_actions_per_turn():
            for enemy in living_hostile_combatants(battle, actor.player_id):
                if (enemy.physical_immunity or enemy.total_shields() or enemy.dodge_charges
                        or not battle.unit_can_be_selected(enemy, actor=actor)[0]):
                    continue
                value = _damage_priority(enemy, battle.damage_rule.calculate_damage(power, enemy.stat("defense")))
                if value:
                    attack_targets.append((battle.unit_cells(enemy), value))
        windows = self._fan_windows(battle, actor, power)
        self_harm = (0.0 if actor.magic_immunity or actor.dodge_charges else
                     1.3 * _damage_priority(actor, battle.damage_rule.calculate_damage(power, actor.stat("defense"))))
        attack_values, fan_values = {}, {}
        for cell in cells:
            attack_values[cell] = max((value for body, value in attack_targets
                                       if any(cell.distance_to(target) <= reach
                                              and battle.cells_are_straight_aligned(cell, target) for target in body)),
                                      default=0.0)
            best_fan = 0.0
            for value, x0, x1, y0, y1 in windows:
                if value <= best_fan:
                    break
                if not (x0 - reach <= cell.x <= x1 + reach and y0 - reach <= cell.y <= y1 + reach):
                    continue
                penalty = self_harm if x0 <= cell.x <= x1 and y0 <= cell.y <= y1 else 0.0
                best_fan = max(best_fan, value - penalty)
            fan_values[cell] = best_fan
        combined = {cell: max(attack_values[cell], fan_values[cell]) for cell in cells}
        plan = normal_move_details(battle, actor, cells, combined)
        reserved = [cell for cell in (plan.offense, plan.retreat) if cell is not None]
        for values in (attack_values, fan_values):
            best = max(cells, key=lambda cell: values[cell], default=None)
            if best is not None and values[best] > 0:
                reserved.append(best)
        detailed = set(list(dict.fromkeys([*reserved, *plan.detailed]))[:8])
        return NormalMoveShortlist(tuple(cell for cell in cells if cell in detailed), plan.offense, plan.retreat)


class JoeTouchdownCandidates(SkillCandidatePlan):
    def prepare_payloads(self, battle, actor, action, skill, payloads, profile,
                         instant_only, shared, pre_scored, prequalified):
        from wujiang.tactical.prediction import note
        from wujiang.tactical.rooms.ai_types import difficulty_profile

        if (skill.code == "joe_touchdown" and skill.stored_code == "remote_dragon_breath"
                and profile == difficulty_profile("standard") and not battle.fast_ai_simulation):
            note("joe_touchdown_legal_regions", len(payloads))
            if len(payloads) > 8:
                power = actor.stat("attack")
                ranked = sorted(range(len(payloads)), key=lambda index: self._region_value(
                    battle, actor, payloads[index], power), reverse=True)
                payloads = [payloads[index] for index in ranked[:8]]
            note("joe_touchdown_detailed_regions", len(payloads))
        return super().prepare_payloads(battle, actor, action, skill, payloads, profile,
                                        instant_only, shared, pre_scored, prequalified)

    @staticmethod
    def _region_value(battle: Battle, actor: Unit, payload: dict[str, Any], power: float) -> float:
        cells = battle.payload_positions(payload["copied_payload"], "cells")
        region = set(cells)
        queued = None
        value = 0.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity or not battle.unit_can_be_selected(target, actor=actor)[0]:
                continue
            hostile = target.player_id != actor.player_id
            if target.total_shields():
                impact = 18.0
            elif target.dodge_charges:
                impact = 10.0
            else:
                hits = battle.unit_hit_count_for_cells(target, cells)
                damage = battle.damage_rule.calculate_damage(power + max(0, hits - 1), target.stat("defense"))
                impact = _damage_priority(target, damage)
                if hostile and any(skill.is_displacement_skill and skill.timing in {"passive", "reaction"}
                                   for skill in target.action_skills()):
                    if queued is None:
                        queued = battle.build_queued_action(payload)
                    for option in battle.available_reaction_options(target, queued):
                        reaction = target.skill_map().get(option.action_code)
                        if reaction is None or not reaction.moves_owner_on_use(battle, target, None):
                            continue
                        landings = battle.payload_positions(option.preview, "cells")
                        if any(region.isdisjoint(battle.unit_cells_at(target, cell)) for cell in landings):
                            impact *= 0.25
                            break
            value += impact if hostile else -1.3 * impact
        return value


class JoeFeatherFanSkill(Skill):
    ai_enemy_impact_requirement = False
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("joe_feather_fan", "羽毛扇",
                         "本人轮一次；范内选7×7，按当前攻造成破魔伤害，结束命中者全部有限持续状态。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 7, 7)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return preview

    def queued_payload_metadata(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> dict[str, Any]:
        cells = match_payload_pattern(payload, self.patterns(battle, actor))
        return {"declared_area_cells": positions_to_dict(cells),
                "declared_area_target_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells)]}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, "declared_area_cells")
                or match_payload_pattern(payload, self.patterns(battle, actor)))

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        occupants = battle.effect_units_at_cells(cells)
        frozen_ids = payload.get("declared_area_target_ids")
        if frozen_ids is None:
            return occupants
        return [unit for unit in occupants if unit.unit_id in frozen_ids]

    def directly_damages_on_use(self) -> bool:
        return True

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        battle, actor = context.battle, context.actor
        cells = context.effect_cells(self)
        score = context.area_damage_value(self, cells)
        if any(cell in cells for cell in battle.unit_cells(actor)) and not actor.magic_immunity:
            harm = context.estimate_damage(actor, actor.stat("attack"), ignore_shield=True)
            score -= min(harm, actor.current_hp) * 135.0
            if harm >= actor.current_hp:
                score -= 125.0
        for unit in context.effect_units(self):
            if unit.magic_immunity or unit.skill_non_damage_effects_blocked() or unit.dodge_charges > 0:
                continue
            for status in unit.statuses:
                if status.duration is None:
                    continue
                value = 15.0 + 18.0 * sum(abs(status.modify_stat(stat, 4.0) - 4.0)
                                          for stat in ("attack", "defense", "speed", "attack_range"))
                good_to_remove = status.is_negative_for(battle, unit) == (unit.player_id == actor.player_id)
                score += value if good_to_remove else -value
        return score - 12.0 if score > 12.0 else -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        for target in self.get_target_units_for_payload(battle, actor, payload):
            hit = battle.resolve_damage(DamageContext(
                source=actor, target=target, action_name=self.name, is_skill=True, ignore_shield=True,
                attack_power=actor.stat("attack"), area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))
            recipient = hit.target
            if (not recipient.alive or recipient.banished or recipient.skill_non_damage_effects_blocked()
                    or not damage_followup_effect_applies(hit)):
                continue
            removed = [status for status in list(recipient.statuses) if status.duration is not None]
            for status in removed:
                recipient.remove_status(status, battle)
            if removed:
                battle.record_skill_effect(recipient)
                battle.log_public_event(f"{recipient.name} 的{len(removed)}项持续状态被羽毛扇结束。",
                                        source=actor, target=recipient)


class JoeTouchdownSkill(MimicSkill):
    """A single captured definition uses the existing copied-skill player UI."""

    ai_payload_value_owned = True
    ai_candidate_plan = JoeTouchdownCandidates(ranked=True)
    excluded_codes = MimicSkill.excluded_codes | {"joe_touchdown"}

    def __init__(self) -> None:
        super().__init__()
        self.code = "joe_touchdown"
        self.name = "达阵"
        self.description = "本人轮一次；按原技能费用与次数施放当前储存的一项己方主动技能。"
        self.max_uses_per_turn = 1
        self.stored_source_id: str | None = None
        self.stored_code: str | None = None

    def store(self, battle: Battle, source: Unit, skill: Skill) -> None:
        if self.owner is not None and not any(own.code == skill.code for own in self.owner.skills):
            previous = self.borrowed.get(skill.code)
            fresh = next((definition for definition in source.build_skills()
                          if definition.code == skill.code and type(definition) is type(skill)), None)
            if fresh is None:
                memo = {id(battle): battle, **{id(unit): unit for unit in battle.all_units()}}
                fresh = deepcopy(skill, memo)
                BattleComponent.__init__(fresh, skill.name, skill.description)
            fresh.uses_this_turn = previous.uses_this_turn if previous else 0
            fresh.uses_this_battle = previous.uses_this_battle if previous else 0
            fresh.cooldown_remaining = previous.cooldown_remaining if previous else 0
            fresh._uses_turn_number = previous._uses_turn_number if previous else None
            self.borrowed[skill.code] = fresh.bind(self.owner)
        self.stored_source_id = source.unit_id
        self.stored_code = skill.code

    def stored_source(self, battle: Battle) -> Unit | None:
        return battle.units.get(self.stored_source_id or "") or next(
            (unit for unit in battle.destroyed_units if unit.unit_id == self.stored_source_id), None)

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        source = self.stored_source(battle)
        return [source] if source is not None and self.stored_code is not None else []

    def source_skills(self, source: Unit) -> list[Skill]:
        if self.stored_code is None:
            return []
        stored = self.borrowed.get(self.stored_code) or source.skill_map().get(self.stored_code)
        return [stored] if stored is not None else []

    def borrowed_skill(self, actor: Unit, source: Unit, code: str) -> Skill:
        if code == self.stored_code:
            copied = actor.skill_map().get(code) or self.borrowed.get(code)
            if copied is not None:
                return copied
        return super().borrowed_skill(actor, source, code)

    def declared_skill(self, actor: Unit, payload: dict[str, Any]) -> Skill:
        code = str(payload.get("mimic_skill_code") or "")
        if code == self.stored_code and (own := actor.skill_map().get(code)) is not None:
            return own
        return super().declared_skill(actor, payload)

    def validate_inner_selection(self, battle: Battle, actor: Unit, copied: Skill, inner: dict[str, Any]) -> None:
        if (self.code == "joe_touchdown" and copied.target_mode == "cell"
                and type(copied).queued_payload_metadata is RemoteDragonBreathSkill.queued_payload_metadata
                and type(copied).chosen_cells is RemoteDragonBreathSkill.chosen_cells):
            # The original declaration matches the complete selected rectangle itself.
            return
        super().validate_inner_selection(battle, actor, copied, inner)

    def copyable(self, skill: Skill) -> bool:
        return skill.timing == "active" and skill.code not in self.excluded_codes

    @contextmanager
    def copying(self, actor: Unit, copied: Skill, *, reserve_point: bool = False) -> Iterator[None]:
        original = actor.skills
        actor.skills = [*original] if copied in original else [*original, copied]
        try:
            yield
        finally:
            actor.skills = original

    def _target_skill(self, battle: Battle, actor: Unit,
                      payload: dict[str, Any]) -> tuple[Unit, Skill, dict[str, Any]]:
        source = self.stored_source(battle)
        if source is None or self.stored_code is None:
            raise ActionError("乔尚未储存技能。")
        selected = str(payload.get("mimic_source_id") or payload.get("target_unit_id") or "")
        if selected and selected != source.unit_id:
            raise ActionError("只能放出当前储存的技能。")
        chosen = str(payload.get("mimic_skill_code") or payload.get("copied_skill_code") or "")
        if chosen and chosen != self.stored_code:
            raise ActionError("储存的技能已经改变。")
        copied = self.borrowed_skill(actor, source, self.stored_code)
        inner = dict(payload.get("mimic_payload") or payload.get("copied_payload") or {})
        for key in list(inner):
            if key.startswith(("declared_", "_")) or key in {
                    "resources_prepaid", "queued_resolution", "resolved_target_unit_id", "declaration_id"}:
                inner.pop(key)
        inner.update(type="skill", unit_id=actor.unit_id, skill_code=copied.code)
        return source, copied, inner

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = Skill.can_use(self, battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "乔尚未储存技能。"
        if not payload:
            return True, ""
        if not (payload.get("mimic_skill_code") or payload.get("copied_skill_code")):
            return False, "请选择储存的技能及其目标。"
        try:
            _, copied, inner = self._target_skill(battle, actor, payload)
            with self.copying(actor, copied):
                return copied.can_use(battle, actor, inner)
        except (ActionError, AttributeError, KeyError, TypeError, ValueError) as exc:
            return False, str(exc)

    def prepay_resources(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if not payload.get("mimic_source_id") or not payload.get("queued_resolution"):
            ok, reason = self.can_use(battle, actor, payload)
            if not ok:
                raise ActionError(reason)
            payload.update(self.build_wrapped_action(battle, actor, payload).payload)
        copied = self.declared_skill(actor, payload)
        with self.copying(actor, copied):
            copied.prepay_resources(battle, actor, payload["copied_payload"])
        self.sync_turn_scope(battle)
        self.uses_this_turn += 1
        self.uses_this_battle += 1

    def ai_candidate_payloads(self, context: AISkillCandidateContext) -> list[dict[str, Any]]:
        battle, actor = context.battle, context.actor
        shared = context.require_shared()
        payloads: list[dict[str, Any]] = []
        for source in self.targets(battle, actor):
            copied = self.borrowed_skill(actor, source, self.stored_code or "")
            with self.copying(actor, copied):
                copied_action = shared.copied_skill_action(battle, actor, copied)
                inner_payloads = shared.skill_payloads_for_action(battle, actor, copied_action)
            for inner in inner_payloads:
                payload = {"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                           "target_unit_id": source.unit_id, "mimic_skill_code": copied.code,
                           "copied_payload": inner}
                if shared.payload_is_legal(battle, payload):
                    payloads.append(payload)
        return payloads

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        from wujiang.tactical.rooms.simple_ai import _skill_from_preview
        from wujiang.tactical.rooms.tendency.decide import _skill_payload

        results: list[dict[str, Any]] = []
        for entry in (action.get("preview") or self.preview(battle, actor)).get(
                "selection", {}).get("targets", []):
            source = self.stored_source(battle)
            if source is None or source.unit_id != entry.get("unit_id"):
                continue
            for definition in entry.get("skills", []):
                copied = self.borrowed_skill(actor, source, definition["code"])
                copied_action = definition["action"]
                if not copied_action.get("available"):
                    continue
                with self.copying(actor, copied):
                    inners = (_skill_from_preview(battle, actor, copied_action),
                              _skill_payload(battle, actor, copied_action))
                for inner in inners:
                    if inner is None:
                        continue
                    wrapped = {"type": "skill", "unit_id": actor.unit_id,
                               "skill_code": self.code, "target_unit_id": source.unit_id,
                               "mimic_skill_code": copied.code, "copied_payload": inner}
                    if self.can_use(battle, actor, wrapped)[0] and wrapped not in results:
                        results.append(wrapped)
        return results

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        _, copied, inner = self._target_skill(battle, actor, payload)
        with self.copying(actor, copied):
            score = copied.ai_payload_value(battle, actor, inner)
        if score is not None:
            return score
        target = battle.units.get(str(inner.get("target_unit_id") or ""))
        if target is not None:
            if copied.target_mode == "enemy" and target.player_id == actor.player_id:
                return -1000.0
            if copied.target_mode == "ally" and target.player_id != actor.player_id:
                return -1000.0
        return 25.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                                  targets: list[Unit] | None = None, shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool | None:
        if self.code != "joe_touchdown" or shared is None:
            return None
        inner_context = self.ai_payload_context(battle, actor, payload, shared)
        if inner_context is None:
            return False
        _, copied, inner, copied_action = inner_context
        with self.copying(actor, copied):
            return shared.skill_payload_has_effective_enemy_impact(battle, actor, copied_action, inner)

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        battle, actor, payload = context.battle, context.actor, context.payload
        touchdown = self.code == "joe_touchdown"
        try:
            _, copied, inner = self._target_skill(battle, actor, payload)
            if touchdown:
                if (not (payload.get("mimic_skill_code") or payload.get("copied_skill_code"))
                        or not Skill.can_use(self, battle, actor, payload)[0]):
                    return -1000.0
                with self.copying(actor, copied):
                    if not copied.can_use(battle, actor, inner)[0]:
                        return -1000.0
            elif not self.can_use(battle, actor, payload)[0]:
                return -1000.0
        except (ActionError, AttributeError, KeyError, TypeError, ValueError):
            return -1000.0
        with self.copying(actor, copied):
            copied_action = {"code": copied.code, "name": copied.name, "kind": "skill",
                             "timing": copied.timing, "target_mode": copied.target_mode,
                             "preview": copied.preview(battle, actor),
                             "_skill_object": copied}
            value = context.shared.copied_skill_score(context, copied_action, inner) - 10.0
        if touchdown and copied.code == "add_mana" and value > 0:
            value += self.immediate_mana_followup_value(context, inner)
        return value

    def immediate_mana_followup_value(self, context: AISkillScoreContext, payload: dict[str, Any]) -> float:
        battle, shared = context.battle, context.shared
        recipient = battle.units.get(str(payload.get("target_unit_id") or ""))
        if (recipient is None or recipient is context.actor or recipient is not battle.peek_next_turn_unit()
                or battle.required_turn_attack(battle.current_turn_bundle_units())[0] is not None):
            return 0.0
        scores = []
        for grant in (False, True):
            with shared.probe_rollback(battle):
                if grant and recipient.gain_mana(1.0) <= 0:
                    return 0.0
                battle.end_turn()
                if battle.current_turn_unit() is not recipient or battle.pending_chain is not None:
                    return 0.0
                best = max(0.0, shared.best_attack_score(battle, recipient, context.profile))
                for skill in recipient.skill_map().values():
                    if skill.timing != "active" or not skill_declares_damage(skill):
                        continue
                    for action in shared.candidate_payloads_for_skill(battle, recipient, skill):
                        if shared.candidate_is_legal(battle, action):
                            best = max(best, shared.score_candidate(battle, recipient, skill, action, context.profile))
                scores.append(best)
        return max(0.0, scores[1] - scores[0]) * 0.35

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = super().preview(battle, actor)
        for entry in (preview.get("selection") or {}).get("targets", []):
            for definition in entry.get("skills", []):
                if definition["code"] == self.stored_code:
                    definition["action"]["available"] = bool(definition["action"].get("reason") == "")
        return preview

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        self.stored_source_id = None
        self.stored_code = None


class JoeSkillStorageTrait(Trait):
    def __init__(self) -> None:
        super().__init__("友技暂存", "己方其他单位主动技能仅对本人无效，并储存最新一项。")
        self.last_capture: tuple[int, str, str] | None = None

    def _capture(self, battle: Battle, source: Unit | None, target: Unit,
                 *, is_skill: bool, from_field_effect: bool) -> bool:
        owner = self.owner
        if (owner is None or target is not owner or source is None or source is owner
                or source.player_id != owner.player_id or not is_skill or from_field_effect):
            return False
        queued = battle.resolving_action
        if queued is None or queued.action_type not in {"skill", "skill_effect"}:
            return False
        if (queued.action_type == "skill_effect"
                and queued.payload.get("origin_action_type") != "skill"):
            return False
        code = str(queued.payload.get("origin_skill_code") or queued.payload.get("skill_code") or "")
        skill = source.skill_map().get(code)
        if skill is None or skill.timing != "active":
            return False
        storage = owner.skill_map().get("joe_touchdown")
        if not isinstance(storage, JoeTouchdownSkill):
            return False
        if queued.payload.get("mimic_skill_code"):
            skill = skill.effective_skill_for_payload(battle, source, queued.payload)
        if not storage.copyable(skill):
            return False
        code = skill.code
        key = (battle.turn_number, str(queued.payload.get("declaration_id") or ""), code)
        if key != self.last_capture:
            storage.store(battle, source, skill)
            self.last_capture = key
            battle.log_public_event(f"{owner.name} 抵消并储存了己方【{skill.name}】。", source=source, target=owner)
        return True

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self._capture(battle, ctx.actor, ctx.target,
                         is_skill=ctx.is_skill, from_field_effect=ctx.from_field_effect):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 储存己方主动技能，该技能对本人无效。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._capture(battle, ctx.source, ctx.target,
                         is_skill=ctx.is_skill, from_field_effect=ctx.from_field_effect):
            ctx.cancelled = True
            ctx.reason = f"{ctx.target.name} 储存己方主动技能，该技能对本人无效。"
