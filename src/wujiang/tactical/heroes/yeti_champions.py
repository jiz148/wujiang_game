"""R383/R384 Yeti champions: public choices, short Frost, and blocked-hit recoil."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill,
    StatusEffect, Trait, Unit, direct_scoring,
)
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.mechanics.frost_weather import FrostWeatherEffect, ice_lineage


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class YetiFrostTrait(Trait):
    def __init__(self, name: str = "寒霜体质") -> None:
        super().__init__(name, "寒霜中不受非伤害技能影响，每段将受伤害有1/2概率无效。")

    def _frosted(self) -> bool:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if ref is not None else None
        return bool(battle is not None and battle.has_weather("寒霜"))

    def blocks_skill_non_damage_effects(self) -> bool:
        return self._frosted()

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor is self.owner and self._frosted() and skill.code in {"harden", "protection"}:
            return True, "寒霜中本单位不受该非伤害技能效果。"
        return False, ""

    def accepts_status(self, status: StatusEffect) -> bool:
        return not self._frosted() or not getattr(status, "is_skill_effect", True)

    def on_before_hp_loss(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.target is self.owner and battle.has_weather("寒霜")
                and ctx.raw_damage is not None and ctx.raw_damage > 0):
            ctx.complete_block_chance = 1 - (1 - ctx.complete_block_chance) * 0.5
            ctx.complete_block_label = "耶提寒霜免伤"


class SmallFrostSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("small_frost", "小寒霜",
                         "本战一次；天气变为寒霜2轮，非冰单位速-1且技能魔费+1。",
                         max_uses_per_battle=1, target_mode="self")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if battle.has_weather("寒霜"):
            return -100.0
        score = 10.0 + (1 - actor.current_hp / max(0.25, actor.max_health)) * 45.0
        for unit in battle.all_units():
            if not _present(unit) or ice_lineage(battle, unit):
                continue
            score += 17.0 if unit.player_id != actor.player_id else -21.0
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        battle.add_field_effect(FrostWeatherEffect(duration=2), source=actor)


class YetiExtraAttack(StatusEffect):
    def __init__(self) -> None:
        super().__init__("拾石追加攻击", "本轮普通攻击次数+1。", duration=1,
                         tick_scope="owner_turn_end")

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return value + 1


class YetiNextArrow(StatusEffect):
    def __init__(self) -> None:
        super().__init__("拾石远射", "下一次普通攻击范3，无法回避。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(value, 3.0) if stat_name == "attack_range" else value

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        return {"cannot_evade": True} if actor is self.owner and (payload or {}).get("attack_variant") != "allied_heal" else {}

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is self.owner and not payload.get("basic_attack_cancelled") and self.owner is not None:
            self.owner.remove_status(self, battle)


class YetiBlessingStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("自然加护攻守", "攻守各+1，持续1轮。", duration=2,
                         tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in {"attack", "defense"} else value


class YetiChoiceSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True
    choice_prompt = ""
    option_labels: dict[str, str] = {}

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        allowed, reason = super().can_use(battle, actor, payload)
        if allowed and actor.skill_non_damage_effects_blocked():
            return False, "寒霜中本单位不受非伤害技能影响。"
        return allowed, reason

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def _restore_value(self, actor: Unit) -> float:
        return (max(0.0, actor.max_health - actor.current_hp) * 75.0
                + max(0.0, actor.max_mana() - actor.current_mana) * 16.0)

    def option_score(self, battle: Battle, actor: Unit, choice: str) -> float:
        raise NotImplementedError

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if actor.skill_non_damage_effects_blocked():
            return -100.0
        return max(self.option_score(battle, actor, item) for item in self.option_labels) * 0.5 - 3.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if (prompt.get("kind") != "required_option_selection"
                or prompt.get("action_name") != self.choice_prompt
                or actor is not self.owner or context.get("source_unit_id") != actor.unit_id):
            return None
        return self.option_score(battle, actor, choice) if choice in self.option_labels else None

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.skill_non_damage_effects_blocked():
            return
        if (direct_scoring() or getattr(battle, "_ai_probe_active", False)
                or getattr(battle, "_forecasting_action", False)):
            return
        success = battle.roll_chance(0.5, action_name=self.name,
                                     beneficiary_player_id=actor.player_id)
        if not success:
            battle.log_public_event(f"{actor.name} 的【{self.name}】未成功。", source=actor)
            return
        choice = battle.optional_position_choice(
            actor, list(self.option_labels), action_name=self.choice_prompt,
            kind="required_option_selection",
            choice_context={"source_unit_id": actor.unit_id,
                            "option_labels": self.option_labels},
        )
        if choice not in self.option_labels:
            return
        self.apply_choice(battle, actor, choice)

    def apply_choice(self, battle: Battle, actor: Unit, choice: str) -> None:
        raise NotImplementedError

    @staticmethod
    def restore_full(battle: Battle, actor: Unit, action_name: str) -> None:
        actor.current_hp = actor.max_health
        actor.current_mana = actor.max_mana()
        battle.log_public_event(f"{actor.name} 因【{action_name}】血魔全满。", source=actor)


class PickUpStoneSkill(YetiChoiceSkill):
    public_option_effects = {
        "arrow": "本轮多一次普攻。下一次普攻射程变为 3，目标无法回避。",
        "restore": "本轮多一次普攻，并立即回满生命与魔力。",
    }
    choice_prompt = "捡起石头：选择成功效果"
    option_labels = {"arrow": "本轮普攻+1，下次普攻范3且无法回避",
                     "restore": "本轮普攻+1，血魔变满"}

    def __init__(self) -> None:
        super().__init__("pick_up_stone", "捡起石头",
                         "每本人轮可尝试2次；公开1/2成功，成功选追加远射或满血魔。",
                         max_uses_per_turn=2, target_mode="self")

    def option_score(self, battle: Battle, actor: Unit, choice: str) -> float:
        if choice == "restore":
            return 16.0 + self._restore_value(actor)
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((battle.distance_between_units(actor, unit) for unit in enemies), default=99)
        return 18.0 + (24.0 if nearest <= 3 else 6.0) + (0.0 if actor.has_status("拾石远射") else 10.0)

    def apply_choice(self, battle: Battle, actor: Unit, choice: str) -> None:
        actor.add_status(YetiExtraAttack(), source=actor)
        if choice == "arrow":
            if not actor.has_status("拾石远射"):
                actor.add_status(YetiNextArrow(), source=actor)
        else:
            self.restore_full(battle, actor, self.name)
        battle.log_public_event(f"{actor.name} 拾石成功：{self.option_labels[choice]}。", source=actor)


class NaturalBlessingSkill(YetiChoiceSkill):
    public_option_effects = {
        "strength": "攻和守各提高 1 点，持续 1 轮。",
        "restore": "立即回满生命与魔力。",
    }
    choice_prompt = "自然加护：选择成功效果"
    option_labels = {"strength": "攻守各+1，持续1轮", "restore": "血魔变满"}

    def __init__(self) -> None:
        super().__init__("natural_blessing", "自然加护",
                         "每本人轮可尝试1次；公开1/2成功，成功选攻守+1或满血魔。",
                         max_uses_per_turn=1, target_mode="self")

    def option_score(self, battle: Battle, actor: Unit, choice: str) -> float:
        if choice == "restore":
            return self._restore_value(actor)
        return 20.0 if actor.has_status("自然加护攻守") else 43.0

    def apply_choice(self, battle: Battle, actor: Unit, choice: str) -> None:
        if choice == "restore":
            self.restore_full(battle, actor, self.name)
            return
        old = actor.get_status("自然加护攻守")
        if old is not None:
            old.duration = 2
        else:
            actor.add_status(YetiBlessingStatus(), source=actor)
        battle.log_public_event(f"{actor.name} 因自然加护攻守各+1，持续1轮。", source=actor)


class MitiBlockRecoilTrait(Trait):
    def __init__(self) -> None:
        super().__init__("米提挡击反冲", "挡住本单位普攻者沿背离方向最多退6格，撞单位时双方各受一次可连锁攻伤。")

    def basic_attack_secondary_preview_cells(
        self, battle: Battle, actor: Unit, payload: dict[str, Any],
        target_unit_ids: list[str],
    ) -> list[Position]:
        if actor is not self.owner or payload.get("attack_variant") == "allied_heal":
            return []
        preview: set[Position] = set()
        for unit_id in target_unit_ids:
            target = battle.units.get(unit_id)
            if not _present(target) or target.total_shields() <= 0:
                continue
            landing, collision = self.recoil_path(battle, actor, target)
            if landing is None:
                continue
            dx = 0 if landing.x == target.position.x else (1 if landing.x > target.position.x else -1)
            dy = 0 if landing.y == target.position.y else (1 if landing.y > target.position.y else -1)
            step_count = max(abs(landing.x - target.position.x), abs(landing.y - target.position.y))
            preview.update(target.position.offset(dx * step, dy * step)
                           for step in range(1, step_count + 1))
            if collision is not None:
                preview.update(battle.unit_cells(collision))
        return sorted(preview, key=lambda cell: (cell.y, cell.x))

    @staticmethod
    def recoil_path(battle: Battle, actor: Unit, target: Unit) -> tuple[Position | None, Unit | None]:
        if not _present(actor) or not _present(target):
            return None, None
        dx = 0 if target.position.x == actor.position.x else (1 if target.position.x > actor.position.x else -1)
        dy = 0 if target.position.y == actor.position.y else (1 if target.position.y > actor.position.y else -1)
        if dx == 0 and dy == 0:
            return None, None
        landing = target.position
        collision: Unit | None = None
        for step in range(1, 7):
            cell = target.position.offset(dx * step, dy * step)
            if battle.can_place_unit(target, cell, ignore=target, mover=target):
                landing = cell
                continue
            if not battle.in_bounds(cell) or (cell.x, cell.y) in battle.blocked_cells:
                break
            occupants = [unit for unit in battle.units_at(cell, ignore=target)
                         if _present(unit) and not getattr(unit, "standable_terrain", False)]
            if occupants:
                collision = occupants[0]
            break
        return landing, collision

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or payload.get("basic_attack_cancelled"):
            return
        for ctx in damage_contexts:
            if (ctx.source is not actor or ctx.is_skill or not ctx.shield_consumed
                    or not ctx.cancelled or not _present(ctx.target)):
                continue
            target = ctx.target
            landing, collision = self.recoil_path(battle, actor, target)
            if landing is not None and landing != target.position:
                try:
                    battle.move_unit(target, landing, forced=True, straight_only=True,
                                     max_distance=6, tags={"miti_block_recoil", "attack"})
                except ActionError:
                    collision = None
            battle.log_public_event(f"{target.name} 挡住 {actor.name} 的普攻，被反冲推移。",
                                    source=actor, target=target)
            if collision is not None and _present(collision) and _present(target):
                for recipient in (target, collision):
                    battle.queue_skill_effect_action(
                        actor=actor, display_name="挡击反冲碰撞", effect_code="miti_collision",
                        target_units=[recipient], include_cell_units=False,
                        payload={"attack_power": actor.stat("attack"),
                                 "origin_action_type": "attack", "tags": ["attack", "miti_collision"]},
                        effect_resolver=self._resolve_collision,
                    )

    @staticmethod
    def _resolve_collision(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        target = battle.units.get(queued.target_unit_ids[0]) if queued.target_unit_ids else None
        if _present(target):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=float(queued.payload["attack_power"]),
                is_skill=False, action_name="挡击反冲碰撞", tags={"attack", "miti_collision"},
            ))


class MitiAIPolicy(HeroAIPolicy):
    def attack_followup_bonus(self, battle: Battle, actor: Unit, target: Unit,
                              payload: dict[str, Any], expected_damage: float) -> float:
        if not _present(target) or target.total_shields() <= 0 or payload.get("ignore_shield"):
            return 0.0
        landing, collision = MitiBlockRecoilTrait.recoil_path(battle, actor, target)
        score = 5.0 if landing != target.position else 0.0
        if collision is not None:
            for recipient in (target, collision):
                damage = battle.damage_rule.calculate_damage(actor.stat("attack"), recipient.stat("defense"))
                score += (1 if recipient.player_id != actor.player_id else -1.4) * min(damage, recipient.current_hp) * 75
        return score
