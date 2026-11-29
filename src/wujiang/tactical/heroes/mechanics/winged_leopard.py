"""R264 winged leopard leap and eagle eye."""

from __future__ import annotations

from wujiang.tactical.heroes.ai_candidate_plan import POSITIVE_RANKED_CANDIDATES

from typing import Any
from wujiang.tactical.engine.core import ActionError
from wujiang.tactical.engine.core import Battle
from wujiang.tactical.engine.core import HeroUnit
from wujiang.tactical.engine.core import Position
from wujiang.tactical.engine.core import Skill
from wujiang.tactical.engine.core import StatusEffect
from wujiang.tactical.engine.core import Trait
from wujiang.tactical.engine.core import Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import DashMoveSkill
from wujiang.tactical.heroes.common import match_payload_pattern
from wujiang.tactical.heroes.common import pattern_selection_preview
from wujiang.tactical.heroes.common import pattern_signature
from wujiang.tactical.heroes.common import payload_position
from wujiang.tactical.heroes.mechanics.declared_area import DeclaredAreaSkillMixin
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.baseline_reuse import checkpoint_scalar, readonly_scalar_proof
from wujiang.tactical.component_providers import EmptyComponentBranch
from wujiang.tactical.query_purity import readonly_query_methods
from wujiang.tactical.heroes import ai_heuristics

_CONTACT_HELPERS=tuple((ai_heuristics,name,getattr(ai_heuristics,name),
    EmptyComponentBranch(name,getattr(ai_heuristics,name)))
    for name in ('has_attack_window','ordinary_origins','present_enemies','ready_skills','attack_window_predicate'))


class WingedLeopardLeapSkill(DashMoveSkill):
    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return context.winged_leap_score()

    def ai_contact_value(self, battle, actor, services, *, allow_leap=True, allow_move=True) -> float:
        if allow_leap:
            return self._ai_contact_value(battle,actor,services,allow_leap=allow_leap,allow_move=allow_move)
        return checkpoint_scalar(battle,(id(self),id(actor),allow_move),
            lambda:self._ai_contact_value(battle,actor,services,allow_leap=False,allow_move=allow_move),
            lambda:self._ai_contact_query_proof(battle,actor,services))

    def _ai_contact_query_proof(self,battle,actor,services):
        from wujiang.tactical.rooms import ai
        from wujiang.tactical.direct_queries import _raw
        from wujiang.tactical.engine.core import BattleComponent
        if services is not ai or not ai._lazy_position_query_bindings_match():
            return None
        proof=readonly_scalar_proof(battle,(*_CONTACT_HELPERS,
            (type(self),'_ai_contact_value',type(self)._ai_contact_original,self._ai_contact_original_proof)))
        if proof is None:
            return None
        # ready_skills reads these actor-only callbacks in addition to position
        # queries. Unknown/limited-use providers keep the original execution.
        for part in actor.iter_components():
            function=_raw(type(part),'blocks_skill_use')
            declared=getattr(type(part),'_readonly_query_methods',{}).get('blocks_skill_use')
            if ('blocks_skill_use' in vars(part) or function is not BattleComponent.blocks_skill_use
                    and (type(declared) is not EmptyComponentBranch or not declared.matches(function))):
                return None
            proof.codes+=((function,function.__code__),)
            if type(declared) is EmptyComponentBranch:
                proof.proofs+=((declared,function),)
        if any(skill.max_uses_per_battle is not None for skill in actor.action_skills()):
            return None
        # This reviewed path reads existing unit IDs, never either allocator.
        # Queued-action declarations between candidates advance those counters
        # without changing contact value. The original probe consumes no IDs.
        proof.id_independent=True
        return proof

    def _ai_contact_value(self, battle, actor, services, *, allow_leap=True, allow_move=True) -> float:
        from wujiang.tactical.heroes.ai_heuristics import (
            attack_window_predicate, ordinary_origins, present_enemies, ready_skills,
        )
        if actor.position is None:
            return 0.0
        with services.ai_probe_rollback(battle):
            original = actor.position
            all_enemies = present_enemies(battle, actor)
            enemies = [unit for unit in all_enemies
                       if battle.unit_can_be_selected(unit, actor=actor)[0]]
            origins = ordinary_origins(battle, actor) if allow_move else [original]
            # Ordinary move policy may price a subsequent leap. Bound that
            # lookahead to two legal immediate landings, rather than expanding
            # move x leap x move routes for every scoring candidate.
            if allow_leap and enemies and self.can_use(battle, actor, {})[0]:
                cells = services.preview_positions(self.preview(battle, actor).get('cells'))
                cells.sort(key=lambda cell:min(cell.distance_to(unit.position) for unit in enemies))
                for landing in cells[:2]:
                    actor.position = landing
                    origins.extend(ordinary_origins(battle, actor, future=True) if allow_move else [landing])
                actor.position = original
            origins = list(dict.fromkeys(origins))
            attacks = 0 if actor.cannot_attack else max(0, actor.attack_actions_per_turn() - actor.attacks_used)
            support = min(2, sum(skill is not self and skill.target_mode not in {'self', 'none'}
                and (skill.max_uses_per_turn is None or skill.uses_this_turn < skill.max_uses_per_turn)
                and skill.mana_cost <= actor.current_mana for skill in ready_skills(battle, actor))) * 24.0
            best = 0.0
            attack_window=attack_window_predicate(battle,actor,origins)
            for target in enemies:
                if not attack_window(target):
                    continue
                raw = 0.0 if target.physical_immunity else max(0.0,
                    battle.damage_rule.calculate_damage(actor.stat('attack'), target.stat('defense')))
                blocked = min(attacks, target.total_shields() + target.dodge_charges)
                damage = min(target.current_hp, raw * max(0, attacks - blocked))
                value = damage * 100.0 + blocked * 16.0 + support
                if damage >= target.current_hp and damage > 0:
                    value += 90.0
                best = max(best, value)
            danger = sum(max(0.0, battle.damage_rule.calculate_damage(enemy.stat('attack'), actor.stat('defense')))
                         for enemy in all_enemies if not enemy.cannot_attack
                         and battle.unit_target_in_range_and_line(enemy, actor, enemy.targeting_range()))
            return best - min(actor.max_health, danger) * 25.0

    _ai_contact_original=_ai_contact_value
    _ai_contact_original_proof=EmptyComponentBranch('_ai_contact_value',_ai_contact_value)

    def __init__(self) -> None:
        super().__init__(
            "fly_leap",
            "飞跃",
            "普通技能：每回合一次，不费魔，直线飞行移动恰好 3 格。",
            max_distance=3,
            exact_distance=3,
            mana_cost=0,
            max_uses_per_turn=1,
            straight_only=True,
            ignore_units=True,
        )

    def queued_payload_metadata(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> dict[str, Any]:
        destination = payload_position(payload)
        if destination.to_dict() not in self.preview(battle, actor)["cells"]:
            raise ActionError("飞跃必须选择恰好3格且完整身体可落地的位置。")
        return {}


class WingedLeopardMoveResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("飞跃重置移动", "使用飞跃后重置本回合普通移动次数。")

    def on_unit_moved(self, battle: Battle, ctx: Any) -> None:
        owner = self.owner
        if owner is None or ctx.unit.unit_id != owner.unit_id or "fly_leap" not in ctx.tags:
            return
        owner.normal_move_actions_used = 0
        owner.normal_move_steps_used = 0
        owner.move_used = False
        battle.log(f"{owner.name} 使用飞跃，重置了本回合普通移动次数。")


@readonly_query_methods('can_attack_target','blocks_skill_use')
class EagleEyeStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("鹰眼", "不能普攻或使用主动技能。", duration=3, tick_scope="owner_turn_end")

    def can_attack_target(self, battle: Battle, actor: HeroUnit, target: HeroUnit) -> tuple[bool, str]:
        if self.owner is not None and actor.unit_id == self.owner.unit_id:
            return False, "鹰眼使该单位不能攻击。"
        return True, ""

    def blocks_skill_use(self, battle: Battle, actor: HeroUnit, skill: Skill) -> tuple[bool, str]:
        if self.owner is not None and actor.unit_id == self.owner.unit_id and skill.timing == "active":
            return True, "鹰眼使该单位不能使用主动技能。"
        return False, ""


class EagleEyeSkill(DeclaredAreaSkillMixin, Skill):
    ai_nonhostile_throttle_exempt = True

    ai_action_opportunity_excluded = True
    ai_action_control_status = "鹰眼"

    # Score every legal area cheaply; the positive score already proves useful
    # enemy control, so candidate preparation need not replay the impact gate.
    ai_candidate_plan = POSITIVE_RANKED_CANDIDATES

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_control_count_score(context.battle, context.actor, context.payload)

    @staticmethod
    def _ai_denied_actions_value(battle: Battle, unit: Unit) -> float:
        """Three-turn control heuristic, without enumerating action payloads."""
        active_count = 0 if unit.cannot_use_skills else sum(
            skill.timing == "active" and (
                skill.max_uses_per_battle is None
                or skill.uses_this_battle < skill.max_uses_per_battle
                + skill.additional_battle_uses(battle, unit)
            )
            for skill in unit.action_skills()
        )
        return (0.0 if unit.cannot_attack else 24.0) + active_count * 36.0

    def ai_control_count_score(self, battle: Battle, actor: Unit,
                               payload: dict[str, Any]) -> float:
        # One status-only replay preserves recipient redirection, shields,
        # immunity and status-acceptance hooks. Never evaluate enemy attacks,
        # moves or skill effects before/after applying the control.
        from wujiang.tactical.rooms.ai_probe import ai_probe_rollback

        with ai_probe_rollback(battle):
            before = {
                unit.unit_id: (unit, unit.get_status("鹰眼"),
                               self._ai_denied_actions_value(battle, unit))
                for unit in battle.effect_units(battle.all_units())
            }
            old_durations = {
                unit_id: status.duration if status is not None else 0
                for unit_id, (_, status, _) in before.items()
            }
            try:
                cost = self.mana_cost_for_payload(battle, actor, payload)
                queued = battle.build_queued_action(payload)
                battle.resolving_action = queued
                self.execute(battle, actor, queued.payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return -1000.0
            score = 0.0
            useful_enemy = False
            for unit_id, (unit, old_status, value) in before.items():
                status = unit.get_status("鹰眼")
                if status is None or status is old_status or not unit.alive:
                    continue
                old_duration = old_durations[unit_id]
                # An indefinite existing lock gains no additional duration.
                if old_status is not None and old_duration is None:
                    continue
                duration = status.duration or 0
                extra = max(0, duration - max(0, old_duration or 0))
                value *= min(1.0, extra / max(1, duration))
                if unit.player_id == actor.player_id:
                    score -= value * 1.3
                else:
                    score += value
                    useful_enemy |= value > 0
            score -= cost * 12.0
            return score if useful_enemy and score > 0 else -1000.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_control_count_score(battle, actor, payload) > 0

    def __init__(self) -> None:
        super().__init__("eagle_eye", "鹰眼", "普通技能：基础费 1 魔，每回合第一次免费；2*3 范围，无伤害，封锁攻击和主动技能 3 轮。", mana_cost=1, target_mode="cell")

    def mana_cost_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any] | None = None) -> float:
        self.sync_turn_scope(battle)
        return 0.0 if self.uses_this_turn == 0 else super().mana_cost_for_payload(battle, actor, payload)

    def patterns(self, battle: Battle, actor: HeroUnit) -> list[list[Position]]:
        patterns = [*remote_rectangle_patterns(battle, actor, 2, 3), *remote_rectangle_patterns(battle, actor, 3, 2)]
        unique: dict[tuple[tuple[int, int], ...], list[Position]] = {}
        for pattern in patterns:
            unique.setdefault(pattern_signature(pattern), pattern)
        return list(unique.values())

    def chosen_cells(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return battle.payload_positions(payload, "declared_area_cells") or match_payload_pattern(payload, self.patterns(battle, actor))

    def execute(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        for target in battle.effect_units_at_cells(cells):
            ctx = battle.validate_target(
                actor,
                target,
                action_name="鹰眼",
                is_skill=True,
                is_hostile=target.player_id != actor.player_id,
                tags={"skill", "eagle_eye", "control"},
            )
            if ctx.cancelled:
                if ctx.reason:
                    battle.log_public_event(ctx.reason, source=actor, target=target)
                continue
            target = ctx.target
            existing = target.get_status("鹰眼")
            if existing is not None:
                target.remove_status(existing, battle)
            target.add_status(EagleEyeStatus())

    def preview(self, battle: Battle, actor: HeroUnit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        cells = [cell for pattern in self.patterns(battle, actor) for cell in pattern]
        preview.update({
            "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells)
                                if battle.unit_can_be_selected(unit, actor=actor)[0]],
            "secondary_cells": [],
            "requires_target": True,
        })
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: HeroUnit, payload: dict[str, Any]) -> list[HeroUnit]:
        return list(battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload)))  # type: ignore[return-value]


