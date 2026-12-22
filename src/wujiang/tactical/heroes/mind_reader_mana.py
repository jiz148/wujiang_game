"""R085: private mind-reading wager and one-action public-state sketch."""

from __future__ import annotations

from copy import copy
import hashlib
import json
import random
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleComponent, DamageContext, HealContext, Position,
    QueuedAction, Skill, Stats, StatusEffect, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import KnockbackSkill
from wujiang.tactical.heroes.mechanics.clone_split import link_clone_health


def _visible(battle: Battle, observer: Unit, target: Unit) -> bool:
    return (target.alive and target.position is not None and not target.banished
            and not target.is_summon and not target.is_clone
            and battle.unit_can_be_selected(target, actor=observer)[0])


def _public_copy(component: BattleComponent, owner: Unit) -> BattleComponent:
    """Give a copied public component independent identity without cloning the battle graph."""
    replica = copy(component)
    BattleComponent.__init__(replica, component.name, component.description)
    if isinstance(replica, Trait):
        replica.inherit_source_text(component)
    replica.bind(owner)
    return replica


class ManaMindReadProtection(StatusEffect):
    expire_after_followup_tree = True

    def __init__(self, reader_id: str, opposing_player_id: int) -> None:
        super().__init__("读心术：本次保护", "当前连锁的敌方攻击和技能只对该单位无效。")
        self.reader_id = reader_id
        self.opposing_player_id = opposing_player_id

    def protects_from(self, battle: Battle, action: QueuedAction | None) -> bool:
        if action is None or action.source_player_id != self.opposing_player_id:
            return False
        origin = str(action.payload.get("origin_action_type") or action.action_type)
        return origin in {"attack", "basic_attack", "skill"}

    def blocks_declared_action_effect(self, battle: Battle, queued_action: QueuedAction) -> bool:
        return self.protects_from(battle, queued_action)

    def _learn(self, battle: Battle, action: QueuedAction | None) -> None:
        if not self.protects_from(battle, action):
            return
        reader = battle.units.get(self.reader_id)
        if reader is None:
            return
        skill = next((own for own in reader.skills if isinstance(own, ManaMindReadSkill)), None)
        if skill is not None:
            skill.learn_from_action(battle, reader, action)

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.target is self.owner and self.protects_from(battle, battle.resolving_action):
            self._learn(battle, battle.resolving_action)
            ctx.cancelled = True
            ctx.reason = "读心术猜中，本次敌方攻击或技能对该目标无效。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and self.protects_from(battle, battle.resolving_action):
            self._learn(battle, battle.resolving_action)
            ctx.cancelled = True
            ctx.reason = "读心术保护了该目标。"

    def on_before_heal(self, battle: Battle, ctx: HealContext) -> None:
        if ctx.target is self.owner and self.protects_from(battle, battle.resolving_action):
            self._learn(battle, battle.resolving_action)
            ctx.cancelled = True
            ctx.reason = "读心术保护了该目标。"

    def on_before_move(self, battle: Battle, ctx: Any) -> None:
        if ctx.unit is self.owner and self.protects_from(battle, battle.resolving_action):
            self._learn(battle, battle.resolving_action)
            ctx.cancelled = True
            ctx.reason = "读心术保护了该目标。"


class ManaMindReadSkill(Skill):
    requires_choice_replay_when_used = True
    ai_optional_choice_owned = True
    ai_reaction_score_phase = "after_hidden_source"

    def __init__(self) -> None:
        super().__init__("mind_read", "读心术",
                         "随时连锁；对方秘密选0/1后己方猜。猜中则本次敌方攻击和技能对选定友军无效、获得可见被无效技能并回1魔；猜错失1魔并使用震开。",
                         timing="instant", target_mode="ally")
        self._private_ai_bits: dict[str, str] = {}

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        return False, "读心术只在敌方攻击或技能连锁窗口使用。"

    def protected_allies(self, battle: Battle, actor: Unit, queued: QueuedAction) -> list[Unit]:
        if queued.source_player_id == actor.player_id or queued.action_type not in {"attack", "skill", "skill_effect"}:
            return []
        return [battle.units[unit_id] for unit_id in dict.fromkeys(queued.reaction_target_unit_ids)
                if unit_id in battle.units and battle.units[unit_id].player_id == actor.player_id
                and battle.units[unit_id].alive and not battle.units[unit_id].banished]

    def can_react_to(self, battle: Battle, actor: Unit, queued: QueuedAction) -> tuple[bool, str]:
        ok, reason = super().can_react_to(battle, actor, queued)
        if not ok:
            return ok, reason
        return (True, "") if self.protected_allies(battle, actor, queued) else (False, "当前没有受敌方攻击或技能影响的友军。")

    def can_react_with_payload(self, battle: Battle, actor: Unit, queued: QueuedAction,
                               payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_react_with_payload(battle, actor, queued, payload)
        if not ok:
            return ok, reason
        allies = self.protected_allies(battle, actor, queued)
        target_id = str((payload or {}).get("target_unit_id") or "")
        if target_id or len(allies) != 1:
            if target_id not in {unit.unit_id for unit in allies}:
                return False, "请选择当前被影响的一名己方单位。"
        return True, ""

    def reaction_preview(self, battle: Battle, actor: Unit, queued: QueuedAction) -> dict[str, Any]:
        allies = self.protected_allies(battle, actor, queued)
        return {"cells": [cell.to_dict() for unit in allies for cell in battle.unit_cells(unit)],
                "target_unit_ids": [unit.unit_id for unit in allies], "secondary_cells": [],
                "requires_target": True}

    def learn_from_action(self, battle: Battle, actor: Unit, action: QueuedAction | None) -> None:
        if action is None:
            return
        source = battle.units.get(action.actor_id)
        if source is None or source.player_id == actor.player_id or not _visible(battle, actor, source):
            return
        code = str(action.payload.get("origin_skill_code") or action.payload.get("skill_code") or "")
        if not code or code in actor.skill_map():
            return
        original = source.skill_map().get(code)
        if original is None or getattr(original, "hidden", False):
            return
        copied = _public_copy(original, actor)
        copied.uses_this_turn = 0
        copied.uses_this_battle = 0
        copied.cooldown_remaining = 0
        copied._uses_turn_number = None
        actor.skills.append(copied)
        battle.log_public_event(f"{actor.name} 因读心术学会【{original.name}】。", source=actor)

    def react(self, battle: Battle, actor: Unit, payload: dict[str, Any], queued: QueuedAction) -> None:
        allies = self.protected_allies(battle, actor, queued)
        target = next((unit for unit in allies if unit.unit_id == str(payload.get("target_unit_id") or "")),
                      allies[0] if len(allies) == 1 else None)
        if target is None:
            return
        opponent = battle.units.get(queued.actor_id)
        if opponent is None:
            return
        context = {"source_unit_id": actor.unit_id, "mind_read_phase": "secret",
                   "option_labels": {"0": "0", "1": "1"}}
        secret = battle.optional_position_choice(
            opponent, ["0", "1"], action_name="读心术：秘密写下0或1",
            kind="required_option_selection", choice_context=context)
        if secret is None:
            return
        context = {"source_unit_id": actor.unit_id, "mind_read_phase": "guess",
                   "option_labels": {"0": "猜0", "1": "猜1"}}
        guess = battle.optional_position_choice(
            actor, ["0", "1"], action_name="读心术：猜0或1",
            kind="required_option_selection", choice_context=context)
        if guess is None:
            return
        if secret == guess:
            target.add_status(ManaMindReadProtection(actor.unit_id, opponent.player_id), source=actor)
            self.learn_from_action(battle, actor, queued)
            actor.gain_mana(1)
            battle.log_public_event(f"{actor.name} 猜中，读心术保护了{target.name}并回魔1。",
                                    source=actor, target=target)
            return
        actor.spend_mana(1)
        knockback = KnockbackSkill()
        from wujiang.tactical.heroes.ancient_orc import roar_invalidates_displacement

        if roar_invalidates_displacement(battle, lambda: knockback.apply_from_center(battle, actor)):
            battle.log_public_event(f"{actor.name} 猜错并失魔1，【震开】与远古怒吼冲突。", source=actor)
            return
        knockback.apply_from_center(battle, actor)
        battle.log_public_event(f"{actor.name} 猜错，失魔1并发动震开。", source=actor)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raise ActionError("读心术只可在敌方攻击或技能连锁窗口使用。")

    def ai_reaction_payloads(self, battle: Battle, actor: Unit, queued: QueuedAction,
                             option: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "chain_react", "unit_id": actor.unit_id, "action_code": self.code,
                 "target_unit_id": unit.unit_id}
                for unit in self.protected_allies(battle, actor, queued)]

    def ai_lightweight_reaction_candidates(self, battle: Battle, actor: Unit,
                                           queued: QueuedAction) -> list[tuple[float, dict[str, Any]]]:
        return [(self._reaction_value(battle, actor, queued, unit), payload)
                for unit, payload in zip(self.protected_allies(battle, actor, queued),
                                         self.ai_reaction_payloads(battle, actor, queued, {}))]

    def _reaction_value(self, battle: Battle, actor: Unit, queued: QueuedAction, target: Unit) -> float:
        source = battle.units.get(queued.actor_id)
        power = float(queued.payload.get("declared_source_attack") or (source.stat("attack") if source else 0))
        damage = battle.damage_rule.calculate_damage(power, target.stat("defense"))
        if target.total_shields() and not queued.payload.get("ignore_shield"):
            damage = 0
        return (120.0 if damage >= target.current_hp and damage > 0 else 22.0 + damage * 30.0)

    def ai_reaction_score(self, context: Any) -> float:
        target = context.battle.units.get(str(context.payload.get("target_unit_id") or ""))
        return self._reaction_value(context.battle, context.actor, context.queued_action, target) if target else -1000.0

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if context.get("source_unit_id") != self.owner.unit_id or context.get("mind_read_phase") not in {"secret", "guess"}:
            return None
        prompt_id = str(prompt.get("prompt_id") or f"{battle.turn_number}:{context['mind_read_phase']}")
        chosen = self._private_ai_bits.setdefault(prompt_id, str(random.getrandbits(1)))
        return 1.0 if choice == chosen else 0.0


class ThoughtSketchCopy(AbstractHero):
    hero_code = "thought_sketch_clone"
    is_unit_copy = True
    sync_health_with_source = True

    def __init__(self, player_id: int, source: Unit, unit_id: str) -> None:
        self._sketch_source = source
        self.hero_name = source.name
        self.hero_title = source.title
        self.role = source.role
        self.attribute = source.attribute
        self.race = source.race
        self.level = source.level
        self.raw_skill_text = source.raw_skill_text
        self.raw_trait_text = source.raw_trait_text
        self.base_stats = Stats(source.base_stats.attack, source.base_stats.defense,
                                source.base_stats.speed, source.base_stats.attack_range,
                                source.base_stats.mana)
        self.base_footprint_offsets = list(source.base_footprint_offsets)
        self.footprint_offsets = list(source.footprint_offsets)
        self.stat_minimums = dict(source.stat_minimums)
        self.max_health = source.max_health
        super().__init__(player_id, unit_id=unit_id, is_summon=True)
        self.current_hp = source.current_hp
        self.current_mana = source.current_mana
        self.mana_points = source.mana_points
        self.allow_unbounded_mana = source.allow_unbounded_mana
        self.shields = source.shields
        self.temporary_shields = source.temporary_shields
        self.magic_immunity = source.magic_immunity
        self.physical_immunity = source.physical_immunity
        self.has_flying = source.has_flying
        self.statuses = [_public_copy(status, self) for status in source.statuses
                         if not getattr(status, "hidden", False)]
        del self._sketch_source

    def build_skills(self) -> list[Skill]:
        # An action such as 米帕！ may ask the finished mirror for a fresh kit.
        # Use its own public snapshot after releasing the original reference.
        template = getattr(self, "_sketch_source", self)
        return [_public_copy(skill, self) for skill in template.skills
                if not getattr(skill, "hidden", False)]

    def build_traits(self) -> list[Trait]:
        template = getattr(self, "_sketch_source", self)
        return [_public_copy(trait, self) for trait in template.traits
                if not getattr(trait, "hidden", False)]


class ManaThoughtSketchSkill(Skill):
    requires_choice_replay_when_used = True
    ai_optional_choice_owned = True
    ai_payload_value_owned = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("thought_sketch", "思想速写",
                         "每本人轮一次，破魔命中可见单位；在其周围召同状态镜像，镜像立即普攻或施放一个可用技能后破坏。",
                         max_uses_per_turn=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [target for target in battle.all_units() if target is not actor
                and target.alive and target.position is not None and not target.banished
                and (not target.is_summon or target.is_clone or getattr(target, "is_unit_copy", False))
                and battle.unit_can_be_selected(target, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, target, actor.targeting_range())
                and self.destinations(battle, actor, target)]

    def destinations(self, battle: Battle, actor: Unit, target: Unit) -> list[Position]:
        probe = ThoughtSketchCopy(actor.player_id, target, "thought-sketch-probe")
        cells = {neighbor for cell in battle.unit_cells(target)
                 for neighbor in battle.neighbors(cell)}
        return sorted((cell for cell in cells if battle.can_place_unit(probe, cell)),
                      key=lambda cell: (cell.y, cell.x))

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Unit, Position]:
        target = battle.units.get(str(payload.get("resolved_target_unit_id")
                                      or payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            raise ActionError("思想速写需要范内可见且周围有合法落格的单位。")
        try:
            destination = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("请选择镜像的相邻落格。") from exc
        if destination not in self.destinations(battle, actor, target):
            raise ActionError("该格不能放置思想速写镜像。")
        return target, destination

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "没有可速写且周围能落镜像的可见单位。"
        if payload and (payload.get("target_unit_id") or payload.get("x") is not None):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": [cell.to_dict() for unit in targets for cell in battle.unit_cells(unit)],
                "target_unit_ids": [unit.unit_id for unit in targets], "secondary_cells": [],
                "requires_target": True,
                "destinations_by_target": {unit.unit_id: [cell.to_dict() for cell in self.destinations(battle, actor, unit)]
                                           for unit in targets}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        self.selected(battle, actor, payload)
        return {"ignore_shield": True}

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    @staticmethod
    def _option_code(inner: dict[str, Any]) -> str:
        encoded = json.dumps(inner, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        return "action:" + hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:20]

    def _clone_actions(self, battle: Battle, clone: Unit) -> list[tuple[str, dict[str, Any], str]]:
        from wujiang.tactical.rooms.ai import attack_payloads_for_action, skill_payloads_for_action

        result: list[tuple[str, dict[str, Any], str]] = []
        with battle.controlled_action_context(clone):
            for action in battle.action_snapshot_for(clone)["actions"]:
                if not action.get("available"):
                    continue
                if action.get("kind") == "attack":
                    payloads = attack_payloads_for_action(battle, clone, action)
                elif action.get("kind") == "skill" and action.get("timing") in {"active", "instant"}:
                    payloads = skill_payloads_for_action(battle, clone, action)
                else:
                    continue
                for inner in payloads:
                    if inner.get("type") not in {"attack", "skill"}:
                        continue
                    target = battle.units.get(str(inner.get("target_unit_id") or ""))
                    label = str(action.get("name") or action.get("kind"))
                    if target is not None:
                        label += f" → {target.name}"
                    result.append((self._option_code(inner), inner, label))
        return result

    def _clone_action_value(self, battle: Battle, clone: Unit, inner: dict[str, Any]) -> float:
        target = battle.units.get(str(inner.get("target_unit_id") or ""))
        if inner.get("type") == "attack":
            if target is None or target.player_id == clone.player_id:
                return -1000.0
            damage = battle.damage_rule.calculate_damage(clone.stat("attack"), target.stat("defense"))
            return 100.0 + damage * 40.0 + (75.0 if damage >= target.current_hp else 0.0)
        if inner.get("type") != "skill":
            return -1000.0
        skill = clone.skill_map().get(str(inner.get("skill_code") or ""))
        if skill is None:
            return -1000.0
        affected = skill.get_target_units_for_payload(battle, clone, inner)
        enemies = [unit for unit in affected if unit.player_id != clone.player_id]
        allies = [unit for unit in affected if unit.player_id == clone.player_id]
        if (target is not None and target.player_id == clone.player_id
                and skill.target_mode not in {"ally", "self"}):
            return -1000.0
        owned = skill.ai_payload_value(battle, clone, inner)
        if owned is not None:
            return float(owned) + (70.0 if enemies else 15.0 if allies else 0.0)
        if enemies:
            return 85.0 + len(enemies) * 15.0 - len(allies) * 35.0
        if allies and skill.target_mode in {"ally", "self"}:
            return 35.0
        return 10.0 if skill.target_mode in {"none", "self"} else -100.0

    def _remove_clone(self, battle: Battle, clone: Unit) -> None:
        if clone.unit_id not in battle.units:
            return
        clone.current_hp = 0
        clone.alive = False
        battle.remove_unit(clone)
        # Copies made by this action may have died with their HP template.
        if any(not unit.alive for unit in battle.units.values()):
            battle.cleanup_dead_units()
        battle.log_public_event(f"思想速写镜像{clone.name}完成一次行动后破坏。", source=clone)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, destination = self.selected(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的思想速写因目标或落格变化而落空。", source=actor)
            return
        hit = battle.validate_target(actor, target, action_name=self.name,
                                     is_skill=True, is_hostile=target.player_id != actor.player_id,
                                     ignore_shield=True, damage_target=False,
                                     tags={"skill", self.code})
        if hit.cancelled or hit.target is not target:
            return
        if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=self.name):
            return
        # Choice replay rebuilds declarations with new global IDs. Keep the
        # mirror ID stable so the prompted complete-action code still matches.
        clone_id = f"thought-sketch-{actor.unit_id}-{battle.turn_number}-{self.uses_this_battle}"
        clone = ThoughtSketchCopy(actor.player_id, target, clone_id)
        if not battle.can_place_unit(clone, destination):
            return
        battle.summon_unit(clone, destination, summoner=actor)
        link_clone_health(battle, target, clone)
        options = self._clone_actions(battle, clone)
        if not options:
            self._remove_clone(battle, clone)
            return
        labels = {code: label for code, _, label in options}
        values = {code: self._clone_action_value(battle, clone, inner) for code, inner, _ in options}
        choice = battle.optional_position_choice(
            actor, list(labels), action_name="思想速写：选择镜像的一次攻击或技能",
            kind="required_option_selection",
            choice_context={"source_unit_id": actor.unit_id, "thought_sketch_phase": "action",
                            "option_labels": labels, "option_values": values})
        inner = next((item for code, item, _ in options if code == choice), None)
        if inner is None:
            self._remove_clone(battle, clone)
            return
        battle.log_public_event(f"{actor.name} 令思想速写镜像{clone.name}使用{labels[choice]}。",
                                source=actor, target=target)
        with battle.controlled_action_context(clone):
            try:
                battle.start_action_or_chain(inner)
            except ActionError:
                battle.log_public_event(f"{clone.name} 的速写行动因战场变化而落空。", source=clone)
        if clone.unit_id in battle.units:
            cleanup = battle.build_skill_effect_action(
                actor=actor, display_name="思想速写镜像消散", effect_code="thought_sketch_cleanup",
                target_units=[clone], hostile=False,
                effect_resolver=lambda b, _a, _q: self._remove_clone(b, clone))
            battle.queue_followup_action(cleanup)
            if battle.pending_chain is None:
                battle.advance_followup_actions()

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "x": cell.x, "y": cell.y}
                for target in self.targets(battle, actor)
                for cell in self.destinations(battle, actor, target)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            target, destination = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and unit.position is not None]
        attack_opportunity = any(destination.distance_to(unit.position) <= target.targeting_range()
                                 for unit in enemies)
        return 24.0 + (22.0 if attack_opportunity else 0.0) + min(7, len(target.skills)) * 3.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (context.get("source_unit_id") != self.owner.unit_id
                or context.get("thought_sketch_phase") != "action"):
            return None
        return float(context.get("option_values", {}).get(choice, -1000.0))


class ManaMountedRiderSkills(Trait):
    def __init__(self) -> None:
        super().__init__("骑手技能直击", "此单位的技能可直接以坐骑上的单位为目标。")

    def can_skill_target_mounted_rider_directly(self, battle: Battle,
                                                actor: Unit, skill: Skill) -> bool:
        return actor is self.owner


class ManaDamageSourceImmunity(Trait):
    def __init__(self) -> None:
        super().__init__("非攻技伤害无效", "不受到攻击和技能以外的伤害。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is not self.owner:
            return
        action = battle.resolving_action
        origin = (str(action.payload.get("origin_action_type") or action.action_type)
                  if action is not None else "")
        is_attack_or_skill = (origin in {"attack", "basic_attack", "skill"} if action is not None
                              else ctx.is_skill or "attack" in ctx.tags)
        if not is_attack_or_skill:
            ctx.cancelled = True
            ctx.reason = "读心者玛娜不受到攻击和技能以外的伤害。"


class ManaNineMana(Trait):
    def __init__(self) -> None:
        super().__init__("魔上限9", "此单位魔上限为9；初始魔仍为基础魔能力值。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return 9.0 if stat_name == "mana" else value

