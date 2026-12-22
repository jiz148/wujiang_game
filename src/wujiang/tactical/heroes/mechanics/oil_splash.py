"""Area control for the wyvern raider."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, Position, Skill, Unit
from wujiang.tactical.heroes.ai_candidate_plan import UNIT_DEDUPED_RANKED_CANDIDATES
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext
from wujiang.tactical.heroes.common import pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.mechanics.declared_area import DeclaredAreaSkillMixin
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.oil_counter import OilCounter, add_oil, oil_count
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient


class OilSplashSkill(DeclaredAreaSkillMixin, Skill):
    ai_candidate_plan = UNIT_DEDUPED_RANKED_CANDIDATES
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__(
            "oil_splash", "泼油",
            "每回合限一次。对3×3内命中的每个单位放置一个泼油计数点，无伤害，破魔且无视魔免。"
            "每次行动掷六面骰，点数大于持有的计数点才成功。失败仍消耗行动和费用。",
            mana_cost=0.5, max_uses_per_turn=1, target_mode="cell",
        )

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 3, 3)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview.update(target_unit_ids=[], secondary_cells=[], requires_target=True)
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> bool:
        return True

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> bool:
        return True

    def target_can_react_to_effect(self, battle: Battle, actor: Unit, target: Unit,
                                   payload: dict[str, Any]) -> bool:
        return not battle.effect_recipient(target).skill_non_damage_effects_blocked()

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            recipient = piercing_nondamage_recipient(
                battle, actor, target, action_name=self.name, code=self.code,
                ignore_magic_immunity=True, ignore_targeting_restrictions=True,
            )
            if recipient is None:
                continue
            before = oil_count(recipient)
            add_oil(battle, recipient, actor)
            if oil_count(recipient) > before:
                battle.record_skill_effect(recipient)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        patterns = (action.get("preview") or {}).get("selection", {}).get("patterns")
        if patterns is None:
            patterns = [positions_to_dict(cells) for cells in self.patterns(battle, actor)]
        return [dict(type="skill", unit_id=actor.unit_id, skill_code=self.code, cells=cells)
                for cells in patterns]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                         *, context: AISkillScoreContext | None = None) -> float:
        # Candidate patterns already come from the area preview. Score one mark per recipient,
        # even when multiple occupied cells or both a rider and its mount are in the pattern.
        score, followup = -8.0, 0.0
        party = actor.skill_map().get("night_sky_party")
        for target in battle.effect_units_at_cells(battle.payload_positions(payload, "cells")):
            enemy = target.player_id != actor.player_id
            if target.skill_non_damage_effects_blocked() or target.direct_effects_blocked():
                continue
            if enemy and not battle.unit_can_be_selected(target, actor=actor)[0]:
                continue
            anti_pierce = any(c.ignores_incoming_piercing for c in target.iter_components())
            if enemy and anti_pierce and target.magic_immunity:
                continue
            value = 32.0 if oil_count(target) < OilCounter.sides else 0.0
            if enemy and target.dodge_charges > 0:
                value = 12.0
            elif (enemy and context and party and not target.magic_immunity and not target.physical_immunity
                  and not target.basic_attack_non_damage_effects_blocked()
                  and (actor.has_status(party.name) or party.cooldown_remaining == 0)
                  and battle.basic_attack_resource_allowed(actor, {})[0]
                  and battle.attack_target_allowed(actor, target)[0]):
                # One attack can follow the splash. Use a cheap damage estimate here,
                # reserving the full damage probe for the actual party decision.
                hit = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
                basic = 0.0 if target.total_shields() else hit
                if hit > 0 and basic < target.current_hp:
                    followup = max(followup, context.hostile_value(target) * 0.8 + basic * 100.0)
            if enemy and target.total_shields() > 0:
                value = 16.0 if anti_pierce else value + 16.0
            score += value if enemy else -1.5 * value
        return score + followup if score > 0 else -1000.0

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload, context=context)
