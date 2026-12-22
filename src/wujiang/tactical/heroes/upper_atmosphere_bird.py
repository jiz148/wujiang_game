"""R218 对大气圈鸟人: named-skill ward, airflow and a flying corridor."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, Skill, StatusEffect,
    TargetContext, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.electric_wind import front_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class DeclaredSkillWard(BattleFieldEffect):
    """A single published active skill loses only its protected recipients."""

    def __init__(self, caster: Unit, skill_code: str, skill_name: str,
                 protected_ids: set[str], created_turn: int) -> None:
        super().__init__("穿透预告", f"{skill_name} 对指定己方鸟人无效，至施术者下次本人轮开始。")
        self.caster_id = caster.unit_id
        self.skill_code = skill_code
        self.skill_name = skill_name
        self.protected_ids = frozenset(protected_ids)
        self.created_turn = created_turn

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if (active_unit is not None and active_unit.unit_id == self.caster_id
                and battle.turn_number > self.created_turn):
            battle.remove_field_effect(self)

    def _blocks(self, battle: Battle, target: Unit, is_skill: bool,
                action_name: str) -> bool:
        if not is_skill or target.unit_id not in self.protected_ids:
            return False
        action = battle.resolving_action
        if action is not None:
            code = str(action.payload.get("skill_code") or
                       action.payload.get("origin_skill_code") or "")
            return code == self.skill_code
        return action_name == self.skill_name

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if self._blocks(battle, ctx.target, ctx.is_skill, ctx.action_name):
            ctx.cancelled = True
            ctx.reason = f"穿透预告使【{self.skill_name}】对 {ctx.target.name} 无效。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if self._blocks(battle, ctx.target, ctx.is_skill, ctx.action_name):
            ctx.cancelled = True
            ctx.reason = f"穿透预告使【{self.skill_name}】对 {ctx.target.name} 无效。"


class BirdPierceDeclaration(Skill):
    public_option_text = "本轮「{choice}」对自己及己方鸟人无效。"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("bird_pierce_declaration", "穿透",
                         "每本人轮一次；宣告场上可见主动技能，该技能一轮内对自己和场上己方鸟人无效。",
                         max_uses_per_turn=1, target_mode="self")

    def options(self, battle: Battle, actor: Unit) -> dict[str, str]:
        result: dict[str, str] = {}
        for unit in battle.all_units():
            if not _present(unit) or (unit is not actor and not battle.unit_can_be_selected(
                    unit, actor=actor)[0]):
                continue
            for skill in unit.skills:
                if skill.is_active and skill.code != self.code:
                    result[skill.code] = skill.name
        return result

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        options = self.options(battle, actor)
        if not options:
            return False, "场上没有可宣告的公开主动技能。"
        if payload and "option_code" in payload and payload["option_code"] not in options:
            return False, "所宣告主动技能当前不可见。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": [], "target_unit_ids": [], "secondary_cells": [],
                "requires_target": True,
                "selection": {"mode": "option", "requires_unit": False,
                              "prompt": "选择要提前防住的公开主动技能。",
                              "options": [{"code": code, "label": name}
                                          for code, name in self.options(battle, actor).items()]}}

    def protected(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.player_units(actor.player_id)
                if _present(unit) and (unit is actor or unit.race == "鸟人")]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "option_code": code}
                for code in self.options(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        code = str(payload.get("option_code") or "")
        if code not in self.options(battle, actor):
            return -1000.0
        protected = self.protected(battle, actor)
        if any(isinstance(effect, DeclaredSkillWard) and effect.skill_code == code
               and effect.caster_id == actor.unit_id for effect in battle.field_effects):
            return -1000.0
        threat = sum(1 for enemy in battle.enemy_units(actor.player_id)
                     if _present(enemy) and code in enemy.skill_map()
                     and any(battle.distance_between_units(enemy, ally)
                             <= max(4, enemy.targeting_range()) for ally in protected))
        return 12.0 + threat * 14.0 + (len(protected) - 1) * 5.0 if threat else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        code = str(payload.get("option_code") or "")
        name = self.options(battle, actor).get(code)
        if name is None:
            battle.log_public_event("穿透预告的技能已不在公开可见名单。", source=actor)
            return
        for effect in list(battle.field_effects):
            if isinstance(effect, DeclaredSkillWard) and effect.caster_id == actor.unit_id:
                battle.remove_field_effect(effect)
        protected = {unit.unit_id for unit in self.protected(battle, actor)}
        battle.add_field_effect(DeclaredSkillWard(actor, code, name, protected, battle.turn_number),
                                source=actor)
        battle.log_public_event(f"{actor.name} 宣告【{name}】一轮内对己方鸟人无效。", source=actor)


class BirdInspireSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("bird_inspire", "激发", "本战一次：基础守-1，基础攻+1。",
                         max_uses_per_battle=1, target_mode="self")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        close = any(battle.distance_between_units(actor, unit) <= actor.targeting_range() + 2
                    for unit in enemies)
        return 22.0 if close and actor.stat("defense") > 1 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        actor.base_stats.defense -= 1
        actor.base_stats.attack += 1
        battle.log_public_event(f"{actor.name} 激发：基础守-1，基础攻+1。", source=actor)


class AirflowSlow(StatusEffect):
    def __init__(self) -> None:
        super().__init__("气流波减速", "速-2，最低1，持续一本人轮。",
                         duration=1, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - 2) if stat_name == "speed" else value


class AirflowWaveSkill(Skill):
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("airflow_wave", "气流波",
                         "每本人轮一次；范内选3×3，敌军无伤、速-2至最低1一轮。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [cells for cells in remote_rectangle_patterns(battle, actor, 3, 3)
                if len(cells) == 9]

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        cached = battle.payload_positions(payload, "declared_airflow_cells")
        return cached or match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "范内没有完整的3×3气流波区域。"
        if payload and "cells" in payload:
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, ValueError, TypeError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [unit.unit_id for unit in battle.enemy_units(actor.player_id)
                                           if _present(unit) and any(
                                               cell in battle.unit_cells(unit)
                                               for pattern in self.patterns(battle, actor) for cell in pattern)],
                       "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        cells = self.chosen(battle, actor, payload)
        return [unit for unit in battle.effect_units_at_cells(cells)
                if unit.player_id != actor.player_id and _present(unit)]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_airflow_cells": positions_to_dict(self.chosen(battle, actor, payload)),
                "declared_airflow_target_ids": [unit.unit_id for unit in
                                                 self.get_target_units_for_payload(battle, actor, payload)]}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]
        return sorted(payloads, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:20]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            targets = self.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, ValueError, TypeError):
            return -1000.0
        gain = sum(max(0.0, target.stat("speed") - max(1.0, target.stat("speed") - 2))
                   * 16.0 for target in targets if not target.magic_immunity
                   and not target.has_status("气流波减速"))
        return gain - 8.0 if gain else -1000.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = set(self.chosen(battle, actor, payload))
        for unit_id in payload.get("declared_airflow_target_ids", []):
            target = battle.units.get(unit_id)
            if not _present(target) or not any(cell in cells for cell in battle.unit_cells(target)):
                continue
            result = battle.validate_target(actor, target, action_name=self.name,
                                            is_skill=True, is_hostile=True)
            if result.cancelled:
                battle.log_public_event(result.reason, source=actor, target=target)
                continue
            target.add_status(AirflowSlow(), source=actor)
            battle.log_public_event(f"{target.name} 被气流波减速一轮。", source=actor, target=target)


class AirRingField(BattleFieldEffect):
    def __init__(self, cells: list[Position]) -> None:
        super().__init__("空气环", "区域内整个身体均被覆盖的飞行单位速无限。")
        self.cells = frozenset(cells)

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells)

    def board_marker(self, battle: Battle) -> str:
        return "环"

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        if stat_name != "speed" or not _present(unit) or not unit.has_flying:
            return value
        body = battle.unit_cells(unit)
        return max(value, float(battle.width * battle.height * 2)) if body and all(
            cell in self.cells for cell in body) else value


class AirRingSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("air_ring", "空气环",
                         "本战一次；选身前方向，宽三格至棋边；全身在区内的飞行单位速无限。",
                         max_uses_per_battle=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return front_rectangle_patterns(battle, actor,
                                        depth=max(battle.width, battle.height), width=3)

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        cached = battle.payload_positions(payload, "declared_ring_cells")
        return cached or match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有可展开空气环的方向。"
        if payload and "cells" in payload:
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, ValueError, TypeError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_ring_cells": positions_to_dict(self.chosen(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = set(self.chosen(battle, actor, payload))
        except (ActionError, ValueError, TypeError):
            return -1000.0
        def benefit(unit: Unit) -> float:
            if not _present(unit) or not unit.has_flying or any(
                    isinstance(effect, AirRingField) and all(
                        cell in effect.cells for cell in battle.unit_cells(unit))
                    for effect in battle.field_effects):
                return 0.0
            body = battle.unit_cells(unit)
            distance = min((min(cell.distance_to(zone) for zone in cells) for cell in body), default=99)
            return 44.0 if body and all(cell in cells for cell in body) else max(0.0, 20.0 - 5.0 * distance)
        return (sum(benefit(unit) for unit in battle.player_units(actor.player_id))
                - sum(benefit(unit) for unit in battle.enemy_units(actor.player_id)) - 10.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen(battle, actor, payload)
        battle.add_field_effect(AirRingField(cells), source=actor)
        battle.log_public_event(f"{actor.name} 展开宽三格的空气环。", source=actor)
