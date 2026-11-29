"""R220: the Dark Manticore's sacrifice, poison, and death-time return."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill,
    StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    FlagStatus, PierceSkill, localized_line_patterns, match_payload_pattern,
    pattern_selection_preview, positions_to_dict,
)


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _damage_value(battle: Battle, actor: Unit, target: Unit, *, half_pierce: bool = False) -> float:
    if target.magic_immunity:
        return 0.0
    if target.total_shields() and not half_pierce:
        return 0.0
    power = actor.stat("attack") - (1 if half_pierce and target.total_shields() else 0)
    return min(target.current_hp, battle.damage_rule.calculate_damage(power, target.stat("defense")))


def _sacrifice_value(unit: Unit) -> float:
    """A cheap real opportunity cost, shared by the living and posthumous choices."""
    value = 18.0 if unit.is_clone else 34.0 if unit.is_summon else 80.0 + unit.level * 13.0
    value += unit.current_hp * 20.0 + max(0.0, unit.stat("attack") - 2) * 9.0
    return value


def _grant_growth(battle: Battle, owner: Unit, victim: Unit) -> None:
    old_attack, old_defense = owner.base_stats.attack, owner.base_stats.defense
    owner.base_stats.attack = min(8.0, old_attack + 1)
    owner.base_stats.defense = min(8.0, old_defense + 1)
    owner.current_hp = owner.max_health
    owner.current_mana = owner.max_mana()
    battle.log_public_event(
        f"{owner.name} 破坏友军{victim.name}，攻守成长并恢复满血满魔。",
        source=owner, target=victim,
    )


class ManticoreCollapse(FlagStatus):
    """The below-quarter boundary adds one permanent four-stat loss and heal ban."""

    def __init__(self) -> None:
        super().__init__("地狱毒刺衰弱", "cannot_heal",
                         description="血严格低于1/4后攻守速范各-1，不能回血。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value - 1 if stat_name in {"attack", "defense", "speed", "attack_range"} else value

    def on_direct_heal_applied(self, battle: Battle, amount: float) -> None:
        if self.owner is not None and amount > 0:
            self.owner.current_hp = round(max(0.0001, self.owner.current_hp - amount), 4)


class ManticorePoison(StatusEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("地狱毒刺", "每个英雄轮末失最大血1/4但不会致命；血低于1/4时永久衰弱。")
        self.source_unit_id = source_unit_id

    def _check_collapse(self, battle: Battle) -> None:
        target = self.owner
        if (_present(target) and target.current_hp < target.max_health / 4
                and target.get_status("地狱毒刺衰弱") is None):
            target.add_status(ManticoreCollapse(), source=battle.units.get(self.source_unit_id))
            battle.log_public_event(f"{target.name} 的地狱毒刺发作，四维-1且不能回血。",
                                    source=battle.units.get(self.source_unit_id), target=target)

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner:
            self._check_collapse(battle)

    def lethal_damage_remaining_hp(self, battle: Battle, ctx: DamageContext) -> float | None:
        if ctx.target is self.owner and "manticore_poison_tick" in ctx.tags:
            return 0.0001
        return None

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        target = self.owner
        if not _present(target):
            return
        battle.resolve_damage(DamageContext(
            source=battle.units.get(self.source_unit_id), target=target, attack_power=0,
            raw_damage=target.max_health / 4, is_skill=True, from_field_effect=True,
            ignore_shield=True, ignore_magic_immunity=True, cannot_evade=True,
            action_name="地狱毒刺持续伤害", tags={"manticore_poison_tick"},
        ))
        self._check_collapse(battle)


class ManticoreGrowth(Trait):
    def __init__(self) -> None:
        super().__init__("友军献祭成长", "本人真正破坏己方单位后攻守各+1至8，并恢复满血满魔。")

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        owner = self.owner
        if (_present(owner) and source_unit_id == owner.unit_id
                and destroyed_unit.player_id == owner.player_id
                and destroyed_unit is not owner):
            _grant_growth(battle, owner, destroyed_unit)


class ManticoreResentment(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("hell_resentment", "迁怒",
                         "每本人轮一次；直接破坏范内非分身己方单位，无伤害计算并无视魔免。",
                         max_uses_per_turn=1, target_mode="ally")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if _present(unit) and unit is not actor and not unit.is_clone
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                target.unit_id for target in targets}:
            return False, "迁怒只能选择范内非分身的其他友军。"
        return (True, "") if targets else (False, "范内没有可献祭的非分身友军。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        growth = 38.0 * (actor.base_stats.attack < 8) + 26.0 * (actor.base_stats.defense < 8)
        recovery = (actor.max_health - actor.current_hp) * 115.0
        recovery += max(0.0, actor.max_mana() - actor.current_mana) * 13.0
        return growth + recovery - _sacrifice_value(target) - 10.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError("迁怒目标已失效。")
        checked = battle.validate_target(
            actor, target, action_name=self.name, is_skill=True, is_hostile=True,
            ignore_magic_immunity=True, record_effect_on_validation=False,
        )
        if checked.cancelled or checked.target.skill_non_damage_effects_blocked():
            return
        victim = checked.target
        victim.current_hp = 0
        victim.alive = False
        victim._destroying_source_unit_id = actor.unit_id
        battle.log_public_event(f"{actor.name} 以迁怒直接破坏{victim.name}。",
                                source=actor, target=victim)
        battle.cleanup_dead_units()


class ManticoreDarkClaw(PierceSkill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "dark_claw"
        self.name = "暗之爪"
        self.description = "每3本人轮一次；三格直线技能攻击，半破魔。"
        self.mana_cost = 0
        self.max_uses_per_turn = 1
        self.cooldown_turns = 3

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        patterns: list[list[Position]] = []
        seen: set[tuple[tuple[int, int], ...]] = set()
        actor_cells = {(cell.x, cell.y) for cell in battle.unit_cells(actor)}
        for origin in battle.unit_cells(actor):
            for cells in localized_line_patterns(
                    battle, origin, self.directions(), 3, max_distance=3, touch_distance=1):
                key = tuple((cell.x, cell.y) for cell in cells)
                if key not in seen and not any((cell.x, cell.y) in actor_cells for cell in cells):
                    seen.add(key)
                    patterns.append(cells)
        return patterns

    def half_ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        return True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        for unit in battle.effect_units_at_cells(cells):
            battle.resolve_damage(DamageContext(
                source=actor, target=unit, attack_power=actor.stat("attack"),
                is_skill=True, half_ignore_shield=True, action_name=self.name,
                area_cell_hits=battle.unit_hit_count_for_cells(unit, cells),
                tags={"skill", self.code},
            ))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, ValueError, TypeError):
            return -1000.0
        score, enemy_hit = -16.0, False
        for target in battle.effect_units_at_cells(cells):
            value = _damage_value(battle, actor, target, half_pierce=True) * 100.0
            if target.player_id == actor.player_id:
                score -= value * 1.6
            else:
                score += value
                enemy_hit |= value > 0
        return score if enemy_hit and score > 0 else -1000.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class ManticorePoisonSting(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("hell_poison_sting", "地狱毒刺",
                         "每3本人轮一次；不可被敌方连锁，伤害未曾中毒的敌方并施加永久不致命毒刺。",
                         max_uses_per_turn=1, cooldown_turns=3, target_mode="enemy")
        self.hit_unit_ids: set[str] = set()

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and unit.unit_id not in self.hit_unit_ids
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())
                and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def blocks_target_reaction(self, battle: Battle, reactor: Unit, queued_action: Any) -> bool:
        return (self.owner is not None and queued_action.actor_id == self.owner.unit_id
                and queued_action.payload.get("skill_code") == self.code
                and reactor.player_id != self.owner.player_id)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if payload and payload.get("target_unit_id") and str(payload["target_unit_id"]) not in {
                target.unit_id for target in targets}:
            return False, "地狱毒刺不能再次命中该单位，或目标不在范内。"
        return (True, "") if targets else (False, "没有尚未被地狱毒刺命中的合法敌方目标。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target is not None else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor) or target.magic_immunity:
            return -1000.0
        if target.total_shields():
            return -1000.0
        immediate = _damage_value(battle, actor, target) * 100.0
        future = min(3.0, max(0.0, target.current_hp - 0.0001) * 4) * 18.0
        heal_denial = 28.0 if target.current_hp <= 0.5 else 0.0
        return immediate + future + heal_denial - 20.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError("地狱毒刺目标已失效。")
        ctx = battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"),
            is_skill=True, action_name=self.name, tags={"skill", self.code},
        ))
        recipient = ctx.target
        if (not ctx.cancelled and _present(recipient)
                and not recipient.skill_non_damage_effects_blocked()
                and recipient.unit_id not in self.hit_unit_ids):
            recipient.add_status(ManticorePoison(actor.unit_id), source=actor)
            self.hit_unit_ids.add(recipient.unit_id)
            battle.record_skill_effect(recipient)
            battle.log_public_event(f"{recipient.name} 被地狱毒刺命中。", source=actor, target=recipient)
            mark = recipient.get_status("地狱毒刺")
            if isinstance(mark, ManticorePoison):
                mark._check_collapse(battle)


class ManticoreReturn(BattleFieldEffect):
    ai_optional_choice_owned = True
    requires_turn_end_choice = True

    def __init__(self, owner: Unit, origin: Position) -> None:
        super().__init__("黑暗蝎尾狮待复出", "对方英雄轮末可献祭一名友军在死亡原格复出。")
        self.source_unit_id = owner.unit_id
        self.source_player_id = owner.player_id
        self.origin = origin

    def body(self, battle: Battle) -> Unit | None:
        return next((unit for unit in battle.destroyed_units
                     if unit.unit_id == self.source_unit_id and not unit.alive), None)

    def candidates(self, battle: Battle) -> list[Unit]:
        return [unit for unit in battle.player_units(self.source_player_id) if _present(unit)]

    def delays_elimination(self, battle: Battle, eliminated_player_id: int) -> bool:
        return (eliminated_player_id == self.source_player_id and self.body(battle) is not None
                and bool(self.candidates(battle)))

    def on_before_any_turn_end(self, battle: Battle) -> None:
        if battle.active_player == self.source_player_id:
            return
        owner = self.body(battle)
        if owner is None:
            battle.remove_field_effect(self)
            return
        candidates = self.candidates(battle)
        if not candidates or not battle.unit_entry_allowed(owner)[0]:
            return
        if not battle.can_place_unit(owner, self.origin, mover=owner):
            return
        # The prompt is routed through a live allied unit so all player and AI
        # controllers can identify its side after the hero has been removed.
        proxy = candidates[0]
        choice = battle.optional_position_choice(
            proxy, [unit.unit_id for unit in candidates],
            action_name="黑暗蝎尾狮：选择复出祭品（可放弃）",
            kind="optional_unit_selection",
            choice_context={"manticore_return": self.source_unit_id},
        )
        victim = battle.units.get(str(choice or ""))
        if victim not in candidates:
            return
        victim.current_hp = 0
        victim.alive = False
        victim._destroying_source_unit_id = owner.unit_id
        battle.log_public_event(f"{owner.name} 献祭{victim.name}，准备原格复出。",
                                source=owner, target=victim)
        battle.cleanup_dead_units()
        if not battle.unit_entry_allowed(owner)[0] or not battle.can_place_unit(
                owner, self.origin, mover=owner):
            battle.log_public_event(f"{owner.name} 的原格不再合法，复出失败。", source=owner)
            return
        for status in list(owner.statuses):
            if status.duration is not None:
                owner.remove_status(status, battle)
        owner.alive = True
        owner.banished = False
        owner.current_hp = owner.max_health
        owner.current_mana = owner.max_mana()
        owner.turn_ready = False
        owner.can_act_on_entry_turn = False
        owner.move_used = False
        owner.normal_move_actions_used = 0
        owner.normal_move_steps_used = 0
        owner.attacks_used = 0
        owner.performed_active_skill = False
        owner.moved_this_turn = False
        owner.actions_taken_this_turn = []
        owner.clear_end_of_turn_shields()
        battle.add_unit(owner, self.origin)
        battle.destroyed_units = [unit for unit in battle.destroyed_units
                                  if unit.unit_id != owner.unit_id]
        _grant_growth(battle, owner, victim)
        battle.remove_field_effect(self)
        battle.notify_destroyed_hero_count_changed()
        battle.sync_linked_units()
        battle.log_public_event(f"{owner.name} 在原格献祭复出。", source=owner, target=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("choice_context") or {}).get("manticore_return") != self.source_unit_id:
            return None
        victim = battle.units.get(choice)
        if victim not in self.candidates(battle):
            return -1000.0
        owner = self.body(battle)
        if owner is None:
            return -1000.0
        return 200.0 + owner.level * 12.0 - _sacrifice_value(victim)


class ManticoreRebirth(Trait):
    def __init__(self) -> None:
        super().__init__("原地献祭复出", "真正被破坏后，在对方英雄轮末可献祭一名友军从原格复出。")

    def on_owner_destruction_pending(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or owner.alive or owner.position is None:
            return
        if any(isinstance(effect, ManticoreReturn) and effect.source_unit_id == owner.unit_id
               for effect in battle.field_effects):
            return
        battle.add_field_effect(ManticoreReturn(owner, owner.position), source=owner)
