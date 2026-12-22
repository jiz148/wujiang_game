"""R086 白王。白薙: white-wind exclusion, public-skill theft, and close combat."""

from __future__ import annotations

from copy import copy
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleComponent, BattleFieldEffect, DamageContext,
    Position, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import is_mana_drain_immune, positions_to_dict
from wujiang.tactical.heroes.mechanics.li import AttackLifeStealTrait


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class WhiteWindBarrier(BattleFieldEffect):
    """The active source body supplies one live, eight-cell no-entry ring."""

    def __init__(self, source_id: str) -> None:
        super().__init__("白风结界", "任何单位不得移动或位移到白王周围；白王本人回合末扣1魔。")
        self.source_unit_id = source_id

    def source(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.source_unit_id)
        return unit if _present(unit) else None

    def affected_cells(self, battle: Battle) -> list[Position]:
        source = self.source(battle)
        if source is None:
            return []
        body = set(battle.unit_cells(source))
        return sorted({Position(cell.x + dx, cell.y + dy)
                       for cell in body for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                       if (dx or dy) and battle.in_bounds(Position(cell.x + dx, cell.y + dy))}
                      - body, key=lambda cell: (cell.x, cell.y))

    def board_marker(self, battle: Battle) -> str:
        return "白风结界"

    def allows_unit_position(self, battle: Battle, unit: Unit, position: Position) -> bool:
        source = self.source(battle)
        if source is None or unit.unit_id == source.unit_id:
            return True
        ring = set(self.affected_cells(battle))
        return not any(cell in ring for cell in battle.unit_cells_at(unit, position))

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = self.source(battle)
        if source is None:
            battle.remove_field_effect(self)
            return
        if (ended_player_id != source.player_id
                or not battle.unit_belongs_to_current_turn(source)):
            return
        if not source.can_pay_mana(1) or source.spend_mana(1) < 1:
            battle.remove_field_effect(self)
            battle.log_public_event(f"{source.name} 无法维持白风结界，结界关闭。", source=source)
        else:
            battle.log_public_event(f"{source.name} 为白风结界支付1魔。", source=source)

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        if destroyed_unit.unit_id == self.source_unit_id:
            battle.remove_field_effect(self)


class WhiteWindBarrierSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("white_wind_barrier", "白风结界",
                         "轮初每本人轮最多切换一次；开启须至少1魔。所有单位不能移动或用位移技能落入本人周围8格；本人回合末扣1魔，无法支付即关闭。",
                         max_uses_per_turn=1, target_mode="self")

    def active_field(self, battle: Battle, actor: Unit) -> WhiteWindBarrier | None:
        return next((effect for effect in battle.field_effects
                     if isinstance(effect, WhiteWindBarrier)
                     and effect.source_unit_id == actor.unit_id), None)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if (actor.actions_taken_this_turn or actor.move_used or actor.attacks_used
                or actor.performed_active_skill):
            return False, "白风结界只能在本人回合开始时切换。"
        if self.active_field(battle, actor) is None and not actor.can_pay_mana(1):
            return False, "开启白风结界时须至少有1魔。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        active = self.active_field(battle, actor) is not None
        nearby = [unit for unit in battle.enemy_units(actor.player_id)
                  if _present(unit) and battle.distance_between_units(actor, unit) <= 3]
        if active:
            return 14.0 if actor.current_mana <= 1 and not nearby else -1000.0
        return (22.0 + 9.0 * min(2, len(nearby))
                if nearby and actor.current_mana >= 2 else -1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        existing = self.active_field(battle, actor)
        if existing is not None:
            battle.remove_field_effect(existing)
            battle.log_public_event(f"{actor.name} 关闭白风结界。", source=actor)
        else:
            battle.add_field_effect(WhiteWindBarrier(actor.unit_id), source=actor)
            battle.log_public_event(f"{actor.name} 开启白风结界。", source=actor)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            effect = self.active_field(battle, self.owner)
            if effect is not None:
                battle.remove_field_effect(effect)


class WhiteDreamLostStatus(StatusEffect):
    def __init__(self, caster_id: str, skill_name: str) -> None:
        super().__init__(f"先知梦失技:{caster_id}", f"{skill_name} 被白王暂时夺取。")


class WhiteDreamReceipt(StatusEffect):
    """One transferred skill, its independent borrowed copy, and exact return."""

    def __init__(self, target_id: str, original: Skill, borrowed: Skill,
                 marker: WhiteDreamLostStatus) -> None:
        super().__init__("先知梦持有", f"暂持{original.name}，第三个本人轮末归还。",
                         duration=3, tick_scope="owner_turn_end")
        self.target_id = target_id
        self.original = original
        self.borrowed = borrowed
        self.marker = marker

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        target = battle.units.get(self.target_id)
        if (target is not None and battle.unit_belongs_to_current_turn(target)
                and self.original.cooldown_remaining > 0):
            self.original.cooldown_remaining -= 1

    def on_removed(self, battle: Battle) -> None:
        owner = self.owner
        target = battle.units.get(self.target_id)
        if owner is not None and self.borrowed in owner.skills:
            owner.skills.remove(self.borrowed)
            self.borrowed.on_owner_removed(battle)
        if target is not None:
            if self.original not in target.skills:
                target.skills.append(self.original)
                self.original.on_enter_battle(battle)
            if self.marker in target.statuses:
                target.remove_status(self.marker, battle)
        if owner is not None and target is not None:
            battle.log_public_event(f"{self.original.name} 从{owner.name}返还给{target.name}。",
                                    source=owner, target=target)


class PropheticDream(Skill):
    public_grant_note = "暂持 3 个本人轮"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("prophetic_dream", "先知梦",
                         "每3本人轮一次；从敌方当前持有且已在公开日志成功使用的主动技能中夺取一项，暂持3本人轮。",
                         cooldown_turns=3, target_mode="enemy")

    @staticmethod
    def option_code(skill: Skill) -> str:
        return f"skill:{skill.component_id}"

    def choices(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Skill]]:
        public_uses = set(battle.successful_active_skill_history)
        choices: list[tuple[Unit, Skill]] = []
        for target in battle.enemy_units(actor.player_id):
            if (not _present(target) or target.is_summon or target.is_clone
                    or not battle.unit_can_be_selected(target, actor=actor)[0]):
                continue
            for skill in target.skills:
                if (skill.timing == "active" and not getattr(skill, "hidden", False)
                        and (target.unit_id, skill.code) in public_uses
                        and skill.code not in actor.skill_map()):
                    choices.append((target, skill))
        return choices

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> tuple[Unit, Skill]:
        target_id = str(payload.get("resolved_target_unit_id") or payload.get("target_unit_id") or "")
        option = str(payload.get("option_code") or "")
        for target, skill in self.choices(battle, actor):
            if target.unit_id == target_id and self.option_code(skill) == option:
                return target, skill
        raise ActionError("先知梦须选择一名敌将已公开成功使用的主动技能。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.choices(battle, actor):
            return False, "敌方没有当前持有且公开成功使用过的主动技能。"
        if payload and (payload.get("target_unit_id") or payload.get("option_code")):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        choices = self.choices(battle, actor)
        targets = list(dict.fromkeys(target for target, _ in choices))
        return {"cells": positions_to_dict([cell for target in targets
                                            for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": True,
                              "prompt": "先选敌将，再选已公开成功使用的主动技能。",
                              "options_by_target": {
                                  target.unit_id: [{"code": self.option_code(skill), "label": skill.name}
                                                   for unit, skill in choices if unit is target]
                                  for target in targets}}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target_id = str(payload.get("target_unit_id") or "")
        return [target for target, _ in self.choices(battle, actor)
                if target.unit_id == target_id][:1]

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for target in self.get_target_units_for_payload(battle, actor, payload)
                for cell in battle.unit_cells(target)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        try:
            target, original = self.selected(battle, actor, payload)
        except ActionError:
            battle.log_public_event(f"{actor.name} 的先知梦因目标或技能变化而落空。", source=actor)
            return
        hit = battle.validate_target(actor, target, action_name=self.name,
                                     is_skill=True, is_hostile=True,
                                     tags={"skill", self.code})
        if hit.cancelled or hit.target is not target:
            return
        if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=self.name):
            return
        marker = WhiteDreamLostStatus(actor.unit_id, original.name)
        target.add_status(marker, source=actor)
        target.skills.remove(original)
        original.on_owner_removed(battle)
        build = getattr(target, "build_skills", None)
        borrowed = (next((item for item in build() if item.code == original.code), None)
                    if callable(build) else None)
        if borrowed is None:
            borrowed = copy(original)
            BattleComponent.__init__(borrowed, borrowed.name, borrowed.description)
        borrowed.uses_this_turn = 0
        borrowed.uses_this_battle = 0
        borrowed.cooldown_remaining = 0
        borrowed._uses_turn_number = None
        actor.skills.append(borrowed.bind(actor))
        actor.add_status(WhiteDreamReceipt(target.unit_id, original, borrowed, marker), source=actor)
        battle.log_public_event(f"{actor.name} 从{target.name}夺取已公开技能【{original.name}】。",
                                source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "option_code": self.option_code(skill)}
                for target, skill in self.choices(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            _, skill = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if skill.mana_cost > actor.max_mana() + 1e-9:
            return 9.0  # Denial still has value even if the borrowed skill is too costly.
        return 28.0 + min(3.0, skill.mana_cost) * 5.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class WhiteWindField(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("white_wind_field", "白风立场",
                         "每本人轮一次；周围8格各受体可连锁地受到无伤害破魔效果，向背离本体方向尽量移动一格。",
                         max_uses_per_turn=1, target_mode="self")

    def affected(self, battle: Battle, actor: Unit) -> list[Unit]:
        if actor.position is None:
            return []
        return [unit for unit in battle.effect_units(battle.all_units(), ignore=actor)
                if _present(unit)
                and battle.distance_between_units(actor, unit) == 1]

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.affected(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets
                                            for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        # Each queued recipient opens its own chain window after declaration.
        return []

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for unit in self.affected(battle, actor)
                for cell in battle.unit_cells(unit)]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.affected(battle, actor)
        for index, target in enumerate(targets, start=1):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"白风立场命中{target.name}",
                effect_code="white_wind_push", effect_resolver=self._resolve_push,
                target_units=[target], target_cells=battle.unit_cells(target),
                include_cell_units=False, payload={"ignore_shield": True},
                segment_index=index, segment_count=len(targets),
            )

    def _resolve_push(self, battle: Battle, actor: Unit, queued: Any) -> None:
        target = battle.units.get(queued.target_unit_ids[0]) if queued.target_unit_ids else None
        if not _present(actor) or not _present(target) or target not in self.affected(battle, actor):
            return
        hit = battle.validate_target(actor, target, action_name=self.name,
                                     is_skill=True, is_hostile=actor.is_enemy_of(target),
                                     ignore_shield=True, tags={"skill", self.code})
        if hit.cancelled or hit.target is not target:
            return
        if actor.is_enemy_of(target) and target.total_shields() > 0:
            target.consume_one_shield()
        if battle.destroy_clone_for_skill_effect(target, source=actor, action_name=self.name):
            return
        assert actor.position is not None and target.position is not None
        nearest = min(battle.unit_cells(target), key=lambda cell: actor.position.distance_to(cell))
        dx = (nearest.x > actor.position.x) - (nearest.x < actor.position.x)
        dy = (nearest.y > actor.position.y) - (nearest.y < actor.position.y)
        destination = Position(target.position.x + dx, target.position.y + dy)
        if not (dx or dy) or not battle.can_place_unit(target, destination, ignore=target):
            battle.log_public_event(f"{target.name} 被白风立场命中，但无法后退。", source=actor, target=target)
            return
        moved = battle.move_unit(target, destination, via_skill=True, max_distance=1,
                                 tags={self.code})
        if not moved.cancelled:
            battle.log_public_event(f"{target.name} 被白风立场推离一格（没有伤害）。",
                                    source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.affected(battle, actor)
        value = sum(16.0 if actor.is_enemy_of(target) else -12.0 for target in targets)
        return value if value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None,
                                  action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class WhiteKingDualDrain(AttackLifeStealTrait):
    def __init__(self) -> None:
        super().__init__()
        self.name = "攻击吸血吸魔"
        self.description = "普攻实际造成伤害后，回血1/4，并从敌人吸魔1。"

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        super().on_after_damage(battle, ctx)
        owner = self.owner
        if (owner is None or ctx.source is not owner or ctx.is_skill
                or "attack" not in ctx.tags or ctx.cancelled or ctx.actual_damage <= 0
                or ctx.target.player_id == owner.player_id or is_mana_drain_immune(ctx.target)):
            return
        lost = ctx.target.drain_mana(1)
        if lost > 0:
            owner.gain_mana(lost)
            battle.log_public_event(f"{owner.name} 普攻从{ctx.target.name}吸魔{lost}。",
                                    source=owner, target=ctx.target)


class WhiteKingCloseRangeDamage(Trait):
    def __init__(self) -> None:
        super().__init__("近范伤害限制", "普攻或技能伤害仅在来源正式声明时范为1时有效。")

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        if (owner is None or ctx.target is not owner or ctx.source is None
                or ctx.source.player_id == owner.player_id
                or (not ctx.is_skill and "attack" not in ctx.tags)):
            return
        queued = battle.resolving_action
        declared_range = (queued.payload.get("declared_source_range")
                          if queued is not None and queued.actor_id == ctx.source.unit_id else None)
        source_range = (float(declared_range) if declared_range is not None
                        else ctx.source.targeting_range())
        if source_range != 1:
            ctx.cancelled = True
            ctx.reason = f"{owner.name} 不受声明时来源范不为1的普攻或技能伤害。"
