"""R323's next basic attack and its independently chainable oil hits."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Unit
from wujiang.tactical.heroes.ai_policy import AISkillScoreContext, HeroAIPolicy
from wujiang.tactical.heroes.mechanics.next_five_effects import damage_followup_effect_applies
from wujiang.tactical.heroes.mechanics.oil_counter import oil_count, remove_oil
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient
from wujiang.tactical.rooms.ai_damage_probes import estimate_attack_damage, estimate_skill_damage


_NAME = "夜空派对"
_CODE = "night_sky_party"
_EFFECT = "下一次普攻命中后移除目标全部泼油计数点，每移除1点，额外按本人攻造成1次破魔伤害。"


def _can_ignite(target: Unit) -> bool:
    return (target.alive and not target.banished and target.position is not None
            and oil_count(target) > 0 and not target.direct_effects_blocked()
            and not target.basic_attack_non_damage_effects_blocked()
            and not target.skill_non_damage_effects_blocked() and not target.magic_immunity)


def _queue_hit(battle: Battle, actor: Unit, target: Unit, cells: list[Position],
               index: int, count: int) -> None:
    battle.queue_skill_effect_action(
        actor=actor, display_name=_NAME, effect_code=_CODE,
        payload={"target_unit_id": target.unit_id, "ignore_shield": True,
                 "attack_power": actor.stat("attack")},
        target_units=[target], target_cells=cells, include_cell_units=False,
        segment_index=index, segment_count=count, effect_resolver=_resolve_hit,
        description=f"夜空派对第{index}/{count}次破魔伤害。",
    )


def _resolve_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(queued.payload["target_unit_id"])
    if (target is None or not target.alive or target.banished or target.position is None
            or target not in battle.effect_units_at_cells(queued.target_cells)):
        return
    index, count = queued.payload["segment_index"], queued.payload["segment_count"]
    if index == 1:
        if not _can_ignite(target):
            return
        # Removal and the first hit share one defense check, including evasion.
        if piercing_nondamage_recipient(battle, actor, target, action_name=_NAME, code=_CODE) is None:
            return
        count = remove_oil(battle, target)
        if not count:
            return
        battle.record_skill_effect(target)
        battle.log_public_event(f"【夜空派对】移除 {target.name} 的{count}个泼油计数点。",
                                source=actor, target=target)

    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
        action_name=_NAME, ignore_shield=True, hit_defenses_resolved=index == 1,
        tags={"skill", _CODE},
    ))
    if index < count and target.alive and actor.alive:
        _queue_hit(battle, actor, target, queued.target_cells, index + 1, count)


class NightSkyPartyStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__(_NAME, _EFFECT)

    def piercing_basic_attack_followup_applies(self, battle: Battle, actor: Unit, target: Unit) -> bool:
        return self.owner is actor and _can_ignite(target)

    def on_basic_attack_finished(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        if self.owner is not actor:
            return
        actor.remove_status(self, battle)
        if missed:
            return
        seen: set[str] = set()
        for ctx in damage_contexts:
            target = ctx.target
            # Piercing an existing shield and then dodging is still a miss.
            blocked_by_shield = "shield_blocked_damage" in ctx.modifier_receipts
            if (ctx.source is not actor or ctx.is_skill or target.unit_id in seen
                    or not damage_followup_effect_applies(ctx, allow_on_shield_break=blocked_by_shield)
                    or not _can_ignite(target)):
                continue
            seen.add(target.unit_id)
            _queue_hit(battle, actor, target, battle.unit_cells(target), 1, oil_count(target))


class NightSkyPartySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__(_CODE, _NAME, "3轮一次。" + _EFFECT, cooldown_turns=3, target_mode="self")

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        old = actor.get_status(_NAME)
        if old is not None:
            actor.remove_status(old, battle)
        actor.add_status(NightSkyPartyStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 发动【夜空派对】，下一次普攻命中带油目标时追加破魔伤害。",
                                source=actor, target=actor)

    def extra_hit_value(self, battle: Battle, actor: Unit, target: Unit, basic_damage: float) -> float:
        remaining = target.current_hp - basic_damage
        if (remaining <= 0 or target.physical_immunity or target.dodge_charges
                or not _can_ignite(target)):
            return 0.0
        # Probe a single hit, independent of the number of counters.
        damage = estimate_skill_damage(
            battle, actor, self, {}, target, actor.stat("attack"), cells=[],
            ignore_shield=True, half_ignore_shield=False,
        ) * oil_count(target)
        return min(remaining, damage) * 100.0 + (95.0 if damage >= remaining - 1e-9 else 0.0)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                         *, context: AISkillScoreContext | None = None) -> float:
        if actor.has_status(_NAME) or not battle.basic_attack_resource_allowed(actor, {})[0]:
            return -1000.0
        best = -1000.0
        for target in battle.effect_units(battle.enemy_units(actor.player_id)):
            if not _can_ignite(target) or not battle.attack_target_allowed(actor, target)[0]:
                continue
            basic = estimate_attack_damage(battle, actor, target, {}, attack_power=actor.stat("attack"))
            extra = self.extra_hit_value(battle, actor, target, basic)
            if extra > 0:
                # Use the same target priority as a plain attack, so choosing the
                # preparation doesn't forfeit the value of the attack it enables.
                priority = context.hostile_value(target) * 0.8 if context else 0.0
                best = max(best, basic * 100.0 + extra + priority + 25.0)
        return best

    def ai_priority_score(self, context: AISkillScoreContext) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload, context=context)


class NightSkyPartyAttackPolicy(HeroAIPolicy):
    def attack_followup_bonus(self, battle: Battle, actor: Unit, target: Unit,
                              payload: dict, expected_damage: float) -> float:
        if not actor.has_status(_NAME):
            return 0.0
        skill = actor.skill_map().get(_CODE)
        if not isinstance(skill, NightSkyPartySkill):
            return 0.0
        return skill.extra_hit_value(battle, actor, battle.effect_recipient(target), expected_damage)
