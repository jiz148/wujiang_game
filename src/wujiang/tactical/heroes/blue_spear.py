"""R041 苍枪: three-cell basic line and piercing chain pull."""

from __future__ import annotations

from copy import copy
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleComponent, DamageContext, Position, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.directional_line_attack import DirectionalLineBasicAttack
from wujiang.tactical.heroes.mechanics.foundation import LargePierceSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import damage_followup_effect_applies


class BlueSpearLineAttack(DirectionalLineBasicAttack):
    def __init__(self) -> None:
        super().__init__("苍枪三格普攻", "普攻向所选方向连续命中三格内的敌人。",
                         line_length=3)

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        chain = next((trait for trait in actor.traits if isinstance(trait, BlueSpearChainTrait)), None)
        best: tuple[float, Position] | None = None
        for marker, cells in self.patterns(battle, actor):
            score = 0.0
            for target in battle.effect_units_at_cells(cells):
                if target.player_id == actor.player_id or target.physical_immunity:
                    continue
                damage = min(target.current_hp, max(0.0, battle.damage_rule.calculate_damage(
                    actor.stat("attack"), target.stat("defense"))))
                score += damage * 100.0
                if chain is not None and target.current_hp > damage:
                    score += chain.pull_value(battle, actor, target, cells)
            if score > 0 and (best is None or score > best[0]):
                best = score, marker
        return ({"type": "attack", "unit_id": actor.unit_id,
                 "cells": positions_to_dict([best[1]])} if best is not None else None)


class BlueSpearChainTrait(Trait):
    def __init__(self) -> None:
        super().__init__("苍枪破魔锁链", "普攻命中后以破魔锁链使受体沿枪线尽量靠近本体。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or missed or actor.position is None:
            return
        line = battle.payload_positions(payload, "attack_cells")
        if not line:
            return
        # Resolve the nearest recipient first so each displaced body reserves its slot.
        indexed = {cell: index for index, cell in enumerate(line)}
        contexts = sorted(damage_contexts,
                          key=lambda ctx: (min((indexed[cell] for cell in battle.unit_cells(ctx.target)
                                                if cell in indexed), default=99), ctx.target.unit_id))
        for ctx in contexts:
            target = ctx.target
            if (target.player_id == actor.player_id or not target.alive or target.position is None
                    or target.magic_immunity or target.skill_non_damage_effects_blocked()
                    or not damage_followup_effect_applies(ctx, allow_on_shield_break=True)):
                continue
            self._pull_into_line(battle, actor, target, line)

    def pull_landing(self, battle: Battle, actor: Unit, target: Unit,
                     line: list[Position]) -> Position | None:
        if actor.position is None or target.position is None:
            return None
        current = battle.distance_between_units(actor, target)
        candidates: set[Position] = set()
        for cell in line:
            for dx, dy in target.footprint_offsets:
                candidates.add(cell.offset(-dx, -dy))
        candidates.discard(target.position)
        for landing in sorted(candidates,
                              key=lambda pos: (min(actor_cell.distance_to(target_cell)
                                                   for actor_cell in battle.unit_cells(actor)
                                                   for target_cell in battle.unit_cells_at(target, pos)),
                                               pos.y, pos.x)):
            if (not battle.in_bounds(landing)
                    or min(actor_cell.distance_to(target_cell)
                           for actor_cell in battle.unit_cells(actor)
                           for target_cell in battle.unit_cells_at(target, landing)) >= current
                    or not battle.can_place_unit(target, landing, mover=target)):
                continue
            return landing
        return None

    def pull_value(self, battle: Battle, actor: Unit, target: Unit,
                   line: list[Position]) -> float:
        if (target.magic_immunity or target.skill_non_damage_effects_blocked()
                or target.basic_attack_non_damage_effects_blocked()):
            return 0.0
        landing = self.pull_landing(battle, actor, target, line)
        if landing is None:
            return 0.0
        distance_saved = battle.distance_between_units(actor, target) - min(
            actor_cell.distance_to(target_cell)
            for actor_cell in battle.unit_cells(actor)
            for target_cell in battle.unit_cells_at(target, landing))
        return max(0.0, distance_saved) * 35.0

    def _pull_into_line(self, battle: Battle, actor: Unit, target: Unit,
                        line: list[Position]) -> None:
        landing = self.pull_landing(battle, actor, target, line)
        if landing is not None:
            try:
                battle.move_unit(target, landing, via_skill=True, forced=True,
                                 allow_anywhere=True, max_distance=3,
                                 tags={"blue_spear_chain"})
            except ActionError:
                return
            battle.log_public_event(f"{actor.name} 的破魔锁链把{target.name}拉向枪线。",
                                    source=actor, target=target)


class BlueSpearAIPolicy(HeroAIPolicy):
    def begin_area_attack_score(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any], drain_room: float) -> object | None:
        return battle.payload_positions(battle.resolved_basic_attack_payload(actor, payload),
                                        "attack_cells")

    def area_hit_bonus(self, battle: Battle, actor: Unit, target: Unit,
                       expected_damage: float, state: object | None) -> float:
        if target.physical_immunity or expected_damage >= target.current_hp or not isinstance(state, list):
            return 0.0
        chain = next((trait for trait in actor.traits if isinstance(trait, BlueSpearChainTrait)), None)
        return chain.pull_value(battle, actor, target, state) if chain is not None else 0.0


class BlueSpearFreeSkillTrait(Trait):
    """One mana waiver during each friendly offensive turn, including reactions."""

    def __init__(self) -> None:
        super().__init__("苍枪免魔费", "每个己方进攻回合可免去一次技能的魔费。")
        self.used_turn_number: int | None = None

    def available(self, battle: Battle, actor: Unit) -> bool:
        return (actor is self.owner and actor.alive and actor.position is not None
                and battle.active_player == actor.player_id
                and self.used_turn_number != battle.turn_number)

    def modify_skill_mana_cost(self, battle: Battle, actor: Unit, skill: Skill,
                               payload: dict[str, Any] | None, cost: float) -> float:
        if cost > 0 and self.available(battle, actor):
            return 0.0
        return cost

    def on_own_skill_prepaid(self, battle: Battle, actor: Unit, skill: Skill,
                             *, used_extra_turn_use: bool) -> None:
        if (self.available(battle, actor)
                and skill.base_mana_cost_for_payload(battle, actor, {}) > 0):
            self.used_turn_number = battle.turn_number


class MaxPierceSkill(LargePierceSkill):
    ai_payload_value_owned = True

    def directly_damages_on_use(self) -> bool:
        return True

    def __init__(self) -> None:
        super().__init__(line_length=4, code="max_pierce", name="穿刺（最大）")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "cells": positions_to_dict(cells)}
                for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        score = 0.0
        for target in battle.effect_units_at_cells(cells):
            if target.magic_immunity or target.shields > 0 or target.temporary_shields > 0:
                continue
            damage = min(target.current_hp, max(0.0, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense"))))
            score += (1.0 if target.player_id != actor.player_id else -1.5) * damage * 100.0
        return score - 10.0 * self.mana_cost_for_payload(battle, actor, payload) if score > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class CurseIronSkill(Skill):
    public_grant_limit = 3
    public_grant_note = "取得后附加破魔"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("curse_iron", "诅咒之铁",
                         "每3本人轮免费取得范5内可见敌方武将最后声明的主动技能；本人最多用三次，所得技能破魔。",
                         mana_cost=0, cooldown_turns=3, target_mode="enemy")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 5

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        action = battle.resolving_action
        owner = self.owner
        if (owner is not None and ctx.source is owner and ctx.is_skill and action is not None
                and action.payload.get("skill_code")
                and any(skill.code == action.payload["skill_code"]
                        and getattr(skill, "_blue_spear_borrowed", False)
                        for skill in owner.skills)):
            ctx.ignore_shield = True

    def last_active_skill(self, target: Unit) -> Skill | None:
        code = str(getattr(target, "_last_active_skill_code", "") or "")
        skill = target.skill_map().get(code)
        return skill if skill is not None and skill.timing == "active" else None

    def choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Skill]]:
        options = []
        for target in battle.enemy_units(actor.player_id):
            if (not target.alive or target.position is None or target.banished
                    or target.is_summon or target.is_clone
                    or not battle.unit_can_be_selected(target, actor=actor)[0]
                    or not battle.unit_target_in_range_and_line(actor, target, 5)):
                continue
            skill = self.last_active_skill(target)
            if skill is not None and skill.code not in actor.skill_map():
                options.append((target, skill))
        return options

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        options = self.choices(battle, actor)
        if not options:
            return False, "范内没有可取得的敌方最后主动技能。"
        target_id = str((payload or {}).get("target_unit_id") or "")
        if target_id and not any(target.unit_id == target_id for target, _ in options):
            return False, "该目标没有可取得的公开主动技能。"
        copied_code = str((payload or {}).get("copied_skill_code") or "")
        if copied_code and not any(target.unit_id == target_id and skill.code == copied_code
                                   for target, skill in options):
            return False, "该目标最后使用的主动技能已改变。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        options = self.choices(battle, actor)
        return {"cells": positions_to_dict([cell for target, _ in options
                                            for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target, _ in options],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_skill_declare",
                              "prompt": "选择敌方武将最后使用的公开主动技能。", "verb": "取得",
                              "targets": [
                    {"unit_id": target.unit_id, "name": target.name,
                     "skills": [{"code": skill.code, "name": skill.name}]}
                    for target, skill in options]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target_id = str(payload.get("target_unit_id") or "")
        return [target for target, _ in self.choices(battle, actor)
                if target.unit_id == target_id]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target_id = str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or "")
        chosen = next(((target, skill) for target, skill in self.choices(battle, actor)
                       if target.unit_id == target_id), None)
        if chosen is None:
            raise ActionError("诅咒之铁的公开技能目标已经失效。")
        target, definition = chosen
        build = getattr(target, "build_skills", None)
        fresh = (next((skill for skill in build() if skill.code == definition.code), None)
                 if callable(build) else None)
        if fresh is None:
            fresh = copy(definition)
            BattleComponent.__init__(fresh, fresh.name, fresh.description)
        fresh.uses_this_turn = 0
        fresh.uses_this_battle = 0
        fresh.cooldown_remaining = 0
        fresh._uses_turn_number = None
        fresh.max_uses_per_battle = min(3, fresh.max_uses_per_battle or 3)
        fresh._blue_spear_borrowed = True
        fresh.ignores_shield_for_payload = lambda _battle, _actor, _payload: True
        actor.skills.append(fresh.bind(actor))
        battle.log_public_event(f"{actor.name} 从{target.name}取得【{fresh.name}】，最多可用三次并附加破魔。",
                                source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": target.unit_id,
                 "copied_skill_code": skill.code}
                for target, skill in self.choices(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target_id = str(payload.get("target_unit_id") or "")
        skill = next((skill for target, skill in self.choices(battle, actor)
                      if target.unit_id == target_id), None)
        if skill is None:
            return -1000.0
        nearby = any(battle.distance_between_units(actor, enemy) <= 5
                     for enemy in battle.enemy_units(actor.player_id)
                     if enemy.alive and enemy.position is not None)
        return (38.0 if nearby else 8.0) + min(3.0, skill.mana_cost) * 4.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0
