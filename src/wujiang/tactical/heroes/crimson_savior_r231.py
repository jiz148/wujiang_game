"""R231 confirmed Dragon Fire marks, True Eye and free-skill immunity bypass."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HealContext, Position,
    QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import FlyingTrait, positions_to_dict
from wujiang.tactical.heroes.mechanics.area_helpers import area_patterns_preview
from wujiang.tactical.heroes.mechanics.declared_area import DeclaredAreaSkillMixin
from wujiang.tactical.heroes.mechanics.electric_wind import front_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_effects import (
    apply_piercing_status_effect, damage_followup_effect_applies,
    remote_rectangle_patterns,
)


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class CrimsonFreeSkillTrait(Trait):
    free_skills_ignore_magic_immunity = True

    def __init__(self) -> None:
        super().__init__("真红免费技能穿魔免", "本人不费魔的技能无视魔法免疫。")


class DragonFireCounter(StatusEffect):
    def __init__(self) -> None:
        super().__init__("龙火计数点", "龙火命中累加；真红魔眼以当前点数造成伤害。")
        self.points = 0

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["points"] = self.points
        return data


def dragon_fire_points(target: Unit) -> int:
    status = target.get_status("龙火计数点")
    return status.points if isinstance(status, DragonFireCounter) else 0


def _resolve_dragon_fire_mark(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("dragon_fire_target_id") or ""))
    if not _present(actor) or not _present(target) or target.player_id == actor.player_id:
        return
    skill = actor.skill_map().get("crimson_dragon_fire")
    ignore_immunity = bool(skill and skill.ignores_magic_immunity_for_payload(
        battle, actor, queued.payload))
    check = battle.validate_target(
        actor, target, action_name="龙火计数点", is_skill=True,
        is_hostile=True, ignore_shield=True, ignore_magic_immunity=ignore_immunity,
    )
    if check.cancelled:
        return
    if target.total_shields() > 0:
        target.consume_one_shield()
        battle.log_public_event(f"{target.name} 的1层护盾被龙火计数点贯穿并打碎。",
                                source=actor, target=target)
    mark = target.get_status("龙火计数点")
    if not isinstance(mark, DragonFireCounter):
        mark = DragonFireCounter()
        target.add_status(mark, source=actor)
        if mark not in target.statuses:
            return
    mark.points += 1
    battle.log_public_event(f"{target.name} 获得1个龙火计数点，共{mark.points}点。",
                            source=actor, target=target)


class DragonFireSkill(DeclaredAreaSkillMixin, Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("crimson_dragon_fire", "龙火",
                         "每本人轮一次，范内选2×2区域按当前攻造成技能伤；敌方命中后另行连锁破魔放置龙火点。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [area for area in remote_rectangle_patterns(battle, actor, 2, 2)
                if len(area) == 4]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有可选的完整龙火区域。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "龙火必须选择范内完整2×2区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        ignore_immunity = self.ignores_magic_immunity_for_payload(battle, actor, payload)
        value = -12.0
        for target in battle.effect_units_at_cells(cells):
            if target.magic_immunity and not ignore_immunity:
                continue
            attack = actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                attack, target.stat("defense")))
            immediate = 0.0 if target.total_shields() else damage * 85.0
            impact = immediate + (28.0 if target.player_id != actor.player_id else 0.0)
            value += impact if target.player_id != actor.player_id else -immediate * 1.5
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        candidates = [{"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": self.code, "cells": positions_to_dict(area)}
                      for area in self.patterns(battle, actor)]
        return sorted(candidates, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:24]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = (battle.payload_positions(payload, "declared_area_cells")
                 if "declared_area_cells" in payload else self.chosen_cells(battle, actor, payload))
        ignore_immunity = self.ignores_magic_immunity_for_payload(battle, actor, payload)
        for unit in list(battle.effect_units_at_cells(cells)):
            if not _present(unit):
                continue
            ctx = battle.resolve_damage(DamageContext(
                source=actor, target=unit, attack_power=actor.stat("attack"),
                is_skill=True, ignore_magic_immunity=ignore_immunity,
                area_cell_hits=battle.unit_hit_count_for_cells(unit, cells),
                action_name=self.name, tags={"skill", self.code},
            ))
            recipient = ctx.target
            hit = damage_followup_effect_applies(ctx, allow_on_shield_break=True)
            if (not hit or not _present(recipient)
                    or recipient.player_id == actor.player_id):
                continue
            battle.queue_skill_effect_action(
                actor=actor, display_name="龙火计数点", effect_code="crimson_dragon_fire_mark",
                payload={"dragon_fire_target_id": recipient.unit_id,
                         "ignore_shield": True,
                         "ignore_magic_immunity": ignore_immunity},
                target_units=[recipient], target_cells=battle.unit_cells(recipient),
                include_cell_units=False, hostile=True,
                effect_resolver=_resolve_dragon_fire_mark,
            )


class TrueRedEyeSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("crimson_true_eye", "真红魔眼",
                         "每本人轮一次，范10单敌；破魔、不可回避，按目标当前龙火点数作为攻结算伤害。",
                         max_uses_per_turn=1, target_mode="enemy")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 10

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, 10)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范10内没有可见敌方目标。"
        if payload and payload.get("target_unit_id") and payload["target_unit_id"] not in {unit.unit_id for unit in targets}:
            return False, "真红魔眼目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in self.targets(battle, actor)
                if unit.unit_id == payload.get("target_unit_id")]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": unit.unit_id}
                for unit in self.targets(battle, actor) if dragon_fire_points(unit)]

    def ai_empty_payload_filter_reason(self, context: Any,
                                       preview_patterns: list[Any]) -> str | None:
        del preview_patterns
        return ("no_dragon_fire_points_to_convert"
                if not any(dragon_fire_points(unit) for unit in self.targets(context.battle, context.actor))
                else None)

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        target = targets[0]
        if target.magic_immunity and not self.ignores_magic_immunity_for_payload(battle, actor, payload):
            return -1000.0
        points = dragon_fire_points(target)
        damage = battle.damage_rule.calculate_damage(points, target.stat("defense"))
        return (min(damage, target.current_hp) * 115.0 + (55.0 if damage >= target.current_hp else 0.0)
                if damage > 0 else -1000.0)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            raise ActionError("真红魔眼目标已离开范围。")
        target = targets[0]
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=dragon_fire_points(target), is_skill=True,
            ignore_shield=True,
            ignore_magic_immunity=self.ignores_magic_immunity_for_payload(battle, actor, payload),
            cannot_evade=True, action_name=self.name, tags={"skill", self.code, "pierce"},
        ))


class RedFingerTraitSeal(StatusEffect):
    """Only the target's source-row traits are paused, for one owner turn."""

    suppresses_innate_traits = True

    def __init__(self) -> None:
        super().__init__("暗红一指封特性", "原生特性无效1轮。",
                         duration=1, tick_scope="owner_turn_end")

    def on_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            FlyingTrait.refresh_flight_state(self.owner)


def _resolve_red_finger_seal(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("red_finger_target_id") or ""))
    if not _present(actor) or not _present(target):
        return
    skill = actor.skill_map().get("crimson_red_finger")
    ignore_immunity = bool(skill and skill.ignores_magic_immunity_for_payload(
        battle, actor, queued.payload))
    if apply_piercing_status_effect(
        battle, actor, target, action_name="暗红一指封特性",
        status=RedFingerTraitSeal(), is_skill=True,
        ignore_magic_immunity=ignore_immunity, cannot_evade=False,
        tags={"skill", "crimson_red_finger", "pierce"},
    ):
        FlyingTrait.refresh_flight_state(target)
        battle.log_public_event(f"{target.name} 的原生特性被暗红一指封锁1轮。",
                                source=actor, target=target)


class RedFingerSkill(DeclaredAreaSkillMixin, Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("crimson_red_finger", "暗红一指",
                         "每本人轮一次，伤害身前直线3格；被击中者另受可连锁破魔封原生特性1轮。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return front_rectangle_patterns(battle, actor, depth=3, width=1)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有可选的暗红一指方向。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "暗红一指必须选择身前直线3格。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = -15.0
        ignore_immunity = self.ignores_magic_immunity_for_payload(battle, actor, payload)
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity and not ignore_immunity:
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1),
                target.stat("defense")))
            immediate = 0.0 if target.total_shields() else damage * 85.0
            seal = 35.0 if not target.innate_traits_suppressed() and target.traits else 0.0
            impact = immediate + seal
            value += impact if target.player_id != actor.player_id else -impact * 1.5
        return value

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "cells": positions_to_dict(cells)}
                for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = (battle.payload_positions(payload, "declared_area_cells")
                 if "declared_area_cells" in payload else self.chosen_cells(battle, actor, payload))
        ignore_immunity = self.ignores_magic_immunity_for_payload(battle, actor, payload)
        for unit in list(battle.effect_units_at_cells(cells, ignore=actor)):
            if not _present(unit):
                continue
            ctx = battle.resolve_damage(DamageContext(
                source=actor, target=unit, attack_power=actor.stat("attack"),
                is_skill=True, ignore_magic_immunity=ignore_immunity,
                area_cell_hits=battle.unit_hit_count_for_cells(unit, cells),
                action_name=self.name, tags={"skill", self.code},
            ))
            recipient = ctx.target
            if not damage_followup_effect_applies(ctx, allow_on_shield_break=True) or not _present(recipient):
                continue
            battle.queue_skill_effect_action(
                actor=actor, display_name="暗红一指封特性", effect_code="crimson_red_finger_seal",
                payload={"red_finger_target_id": recipient.unit_id, "ignore_shield": True,
                         "ignore_magic_immunity": ignore_immunity},
                target_units=[recipient], target_cells=battle.unit_cells(recipient),
                include_cell_units=False, hostile=recipient.player_id != actor.player_id,
                effect_resolver=_resolve_red_finger_seal,
            )


class CrimsonHexagramField(BattleFieldEffect):
    """One source round of visible, occupancy-based attack/defense changes."""

    def __init__(self, source: Unit, cells: list[Position], round_number: int) -> None:
        super().__init__("天降六芒阵", "区域内己方攻守+1、敌方攻守-1；离开即失效，持续1轮。")
        self.source_unit_id = source.unit_id
        self.source_player_id = source.player_id
        self.cells = tuple(cells)
        self.cast_round = round_number

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells)

    def board_marker(self, battle: Battle) -> str:
        return "芒"

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        if (stat_name not in {"attack", "defense"} or not _present(unit)
                or not set(self.cells).intersection(battle.unit_cells(unit))):
            return value
        return value + (1 if unit.player_id == self.source_player_id else -1)

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if (active_unit is not None and active_unit.unit_id == self.source_unit_id
                and battle.round_number > self.cast_round):
            battle.remove_field_effect(self)
        elif (battle.round_number > self.cast_round
              and not any(unit.unit_id == self.source_unit_id and unit.alive
                          for unit in battle.all_units())):
            battle.remove_field_effect(self)


class CrimsonHexagramSkill(DeclaredAreaSkillMixin, Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("crimson_hexagram", "天降六芒阵",
                         "本人轮一次；范内3×3固定区域持续1轮，己方攻守+1、敌方攻守-1；不能被连锁。",
                         max_uses_per_turn=1, target_mode="cell")

    @property
    def chain_speed(self) -> int:
        return 3

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [area for area in remote_rectangle_patterns(battle, actor, 3, 3)
                if len(area) == 9]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择范内完整3×3六芒阵区域。"
        return (bool(self.patterns(battle, actor)), "" if self.patterns(battle, actor)
                else "没有合法六芒阵区域。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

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
            cells = set(self.chosen_cells(battle, actor, payload))
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = -8.0
        for unit in battle.all_units():
            if _present(unit) and cells.intersection(battle.unit_cells(unit)):
                value += 22.0 if unit.player_id == actor.player_id else 28.0
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        battle.add_field_effect(CrimsonHexagramField(actor, cells, battle.round_number), source=actor)


class CrimsonAssistantWindSkill(DeclaredAreaSkillMixin, Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("crimson_assistant_wind", "助手之风",
                         "2轮一次；身前3×6区域的己方单位各回1/4血及1魔，本人只回一次。",
                         cooldown_turns=2, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return front_rectangle_patterns(battle, actor, depth=6, width=3)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        patterns = self.patterns(battle, actor)
        if not patterns:
            return False, "没有可选的助手之风方向。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "助手之风必须选择身前3×6区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return area_patterns_preview(battle, actor, self.patterns(battle, actor))

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))
                if unit.player_id == actor.player_id]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        metadata = super().queued_payload_metadata(battle, actor, payload)
        metadata["declared_ally_target_ids"] = [unit.unit_id for unit in
                                                 self.get_target_units_for_payload(battle, actor, payload)]
        return metadata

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
            targets = self.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        targets = [actor] + [unit for unit in targets if unit is not actor]
        return sum(min(unit.max_health - unit.current_hp, unit.max_health / 4) * 60
                   + min(unit.max_mana() - unit.current_mana, 1) * 18
                   for unit in targets) - 12

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = (battle.payload_positions(payload, "declared_area_cells")
                 if "declared_area_cells" in payload else self.chosen_cells(battle, actor, payload))
        declared = set(payload.get("declared_ally_target_ids") or [])
        recipients = [actor] + [unit for unit in battle.effect_units_at_cells(cells)
                                if unit is not actor and unit.player_id == actor.player_id
                                and unit.unit_id in declared]
        for unit in recipients:
            if not _present(unit):
                continue
            battle.heal(HealContext(source=actor, target=unit,
                                    amount=unit.max_health / 4, action_name=self.name))
            unit.gain_mana(1)
            battle.record_skill_effect(unit)


class CrimsonReturnField(BattleFieldEffect):
    """Keep the original hero's return option alive while its body is destroyed."""

    ai_optional_choice_owned = True

    def __init__(self, owner: Unit) -> None:
        super().__init__("真红待归", "本人已毁且人数劣势时，敌方回合末可在友军周围以0魔回场。")
        self.source_unit_id = owner.unit_id
        self.source_player_id = owner.player_id

    def body(self, battle: Battle) -> Unit | None:
        return next((unit for unit in battle.destroyed_units
                     if unit.unit_id == self.source_unit_id and not unit.alive), None)

    def return_options(self, battle: Battle) -> tuple[Unit | None, list[Position]]:
        body = self.body(battle)
        if body is None or not battle.unit_entry_allowed(body)[0]:
            return None, []
        allies = [unit for unit in battle.player_units(self.source_player_id)
                  if _present(unit)]
        enemies = [unit for unit in battle.enemy_units(self.source_player_id)
                   if _present(unit)]
        if not allies or len(allies) >= len(enemies):
            return None, []
        cells = {cell for ally in allies for own in battle.unit_cells(ally)
                 for cell in battle.neighbors(own)
                 if battle.can_place_unit(body, cell, mover=body)}
        return body, sorted(cells, key=lambda cell: (cell.y, cell.x))

    def delays_elimination(self, battle: Battle, eliminated_player_id: int) -> bool:
        return eliminated_player_id == self.source_player_id and bool(self.return_options(battle)[1])

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        if ended_player_id == self.source_player_id:
            return
        body, cells = self.return_options(battle)
        if body is None or not cells:
            return
        controller = next(unit for unit in battle.player_units(self.source_player_id)
                          if _present(unit))
        options = [f"{cell.x},{cell.y}" for cell in cells]
        choice = battle.optional_position_choice(
            controller, options, action_name="真红：选择友军周围回场格",
            kind="optional_placement", choice_context={"crimson_return": body.unit_id,
                                                       "source_unit_id": body.unit_id,
                                                       "placement_cells": positions_to_dict(cells)},
        )
        if choice not in options:
            return
        landing = cells[options.index(choice)]
        if not battle.can_place_unit(body, landing, mover=body):
            return
        for status in list(body.statuses):
            if status.duration is not None:
                body.remove_status(status, battle)
        body.alive = True
        body.banished = False
        body.current_hp = body.max_health
        body.current_mana = 0
        for component in list(body.iter_components()):
            callback = getattr(component, "on_restored_body", None)
            if callable(callback):
                callback(battle)
        body.turn_ready = False
        body.can_act_on_entry_turn = False
        body.move_used = False
        body.normal_move_actions_used = body.normal_move_steps_used = 0
        body.attacks_used = 0
        body.performed_active_skill = body.moved_this_turn = False
        body.actions_taken_this_turn = []
        body.clear_end_of_turn_shields()
        body.position = landing
        battle.destroyed_units = [unit for unit in battle.destroyed_units
                                  if unit.unit_id != body.unit_id]
        battle.units[body.unit_id] = body
        battle.notify_destroyed_hero_count_changed()
        battle.sync_linked_units()
        battle.clear_all_stealth_if_all_heroes_stealthed()
        battle.log_public_event(f"{body.name} 在友军周围以0魔回场。", target=body)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (prompt.get("choice_context") or {}).get("crimson_return") != self.source_unit_id:
            return None
        try:
            x, y = (int(piece) for piece in choice.split(",", 1))
        except (AttributeError, TypeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        listed = (prompt.get("choice_context") or {}).get("placement_cells", [])
        if cell not in [Position(int(item["x"]), int(item["y"])) for item in listed]:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(self.source_player_id) if _present(unit)]
        danger = sum(unit.stat("attack") for unit in enemies
                     if battle.unit_distance_to_cell(unit, cell) <= unit.targeting_range())
        offense = sum(12 for unit in enemies
                      if battle.unit_distance_to_cell(unit, cell) <= 3)
        return 100 + offense - danger * 6


class CrimsonReturnTrait(Trait):
    def __init__(self) -> None:
        super().__init__("真红复归", "己方人数少于敌方时，本体已毁可在敌方回合末于友军周围以0魔回场。")
        self.field: CrimsonReturnField | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = CrimsonReturnField(self.owner)
        battle.add_field_effect(self.field, source=self.owner)
