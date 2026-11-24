"""R157 Lev: a visible battle-dance region, overture, and Jupiter."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HealContext,
    MoveContext, Position, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class BattleDanceField(BattleFieldEffect):
    """Area geometry and its owner-turn lifetime; the recipient trait owns benefits."""

    def __init__(self, source_id: str, cells: list[Position]) -> None:
        super().__init__("战斗演舞曲", "可见舞曲区域；列夫在其中攻守速范+3并自然回复。")
        self.source_id = source_id
        self.cells = frozenset(cells)
        self.owner_turns_left = 3

    def affected_cells(self, battle: Battle) -> list[Position]:
        return sorted(self.cells, key=lambda cell: (cell.y, cell.x))

    def contains(self, battle: Battle, unit: Unit) -> bool:
        return _present(unit) and any(cell in self.cells for cell in battle.unit_cells(unit))

    def board_marker(self, battle: Battle) -> str:
        return "舞"

    def expand(self, battle: Battle, border: int = 2) -> None:
        left = min(cell.x for cell in self.cells) - border
        right = max(cell.x for cell in self.cells) + border
        top = min(cell.y for cell in self.cells) - border
        bottom = max(cell.y for cell in self.cells) + border
        self.cells = frozenset(Position(x, y) for y in range(top, bottom + 1)
                               for x in range(left, right + 1)
                               if battle.in_bounds(Position(x, y)))
        self.owner_turns_left += 2

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = battle.units.get(self.source_id)
        if source is not None and battle.unit_belongs_to_current_turn(source):
            self.owner_turns_left -= 1
            if self.owner_turns_left <= 0:
                battle.remove_field_effect(self)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        result = super().to_public_dict(battle)
        result["duration"] = self.owner_turns_left
        result["source_id"] = self.source_id
        return result


def dance_fields(battle: Battle, unit: Unit, *, source_id: str | None = None) -> list[BattleDanceField]:
    return [effect for effect in battle.field_effects
            if isinstance(effect, BattleDanceField) and effect.contains(battle, unit)
            and (source_id is None or effect.source_id == source_id)]


class LevDanceTrait(Trait):
    def __init__(self) -> None:
        super().__init__("战斗演舞曲增幅", "处于战斗演舞曲时攻守速范+3，且在本人轮初自然回复。")

    def _inside(self) -> tuple[Battle, Unit] | None:
        owner = self.owner
        battle_ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = battle_ref() if battle_ref is not None else None
        if battle is None or owner is None or owner.innate_traits_suppressed():
            return None
        return (battle, owner) if dance_fields(battle, owner) else None

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name in {"attack", "defense", "speed", "attack_range"} and self._inside():
            return value + 3
        return value

    def on_owner_turn_start(self, battle: Battle) -> None:
        active = self._inside()
        if active is None:
            return
        owner = active[1]
        gained = owner.gain_mana(1)
        if gained:
            battle.log_public_event(f"{owner.name} 在战斗演舞曲中自然回魔{gained:g}。", source=owner)
        battle.heal(HealContext(source=owner, target=owner, amount=0.25,
                                action_name="战斗演舞曲自然回复"))


class BattleDanceSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("battle_dance", "战斗演舞曲",
                         "费1魔：在范内选择完整6×6可见舞曲，持续3本人轮。",
                         mana_cost=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [pattern for pattern in remote_rectangle_patterns(battle, actor, 6, 6)
                if len(pattern) == 36]

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有完整合法的战斗演舞曲落区。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择完整合法的6×6落区。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update(target_unit_ids=[], secondary_cells=[], requires_target=True)
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = set(self.chosen_cells(battle, actor, payload))
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        if actor.position is None:
            return -1000.0
        body_covered = any(cell in cells for cell in battle.unit_cells(actor))
        already_active = max((field.owner_turns_left for field in dance_fields(battle, actor)), default=0)
        enemy_coverage = sum(1 for enemy in battle.enemy_units(actor.player_id)
                             if _present(enemy)
                             and any(cell in cells for cell in battle.unit_cells(enemy)))
        return (80.0 if body_covered else 8.0) + enemy_coverage * 14.0 - (
            120.0 if already_active > 1 else 12.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        battle.add_field_effect(BattleDanceField(actor.unit_id, cells), source=actor)
        battle.log_public_event(f"{actor.name} 设下6×6战斗演舞曲。", source=actor)


class LevOvertureAttackStatus(StatusEffect):
    """Three total basic attacks this owner turn, only inside the selected dance."""

    def __init__(self, field: BattleDanceField) -> None:
        super().__init__("序曲攻势", "本轮在所选战斗演舞曲内普攻总次数变为3。",
                         duration=1, tick_scope="owner_turn_end")
        self.field = field

    def modify_attack_actions_per_turn(self, value: int) -> int:
        owner = self.owner
        battle_ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = battle_ref() if battle_ref is not None else None
        return (3 if battle is not None and self.field in battle.field_effects
                and self.field.contains(battle, owner) else value)


class LevPreludeSkill(Skill):
    """Expand one owned dance, extend it, and open this turn's three attacks."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("prelude", "序曲",
                         "每2本人轮一次；把所在一片战斗演舞曲四边各扩2格并延长2本人轮，本轮在其中普攻总次数变为3。",
                         cooldown_turns=2, target_mode="self")

    @staticmethod
    def fields(battle: Battle, actor: Unit) -> list[BattleDanceField]:
        return dance_fields(battle, actor, source_id=actor.unit_id)

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> BattleDanceField:
        code = str(payload.get("option_code") or "")
        field = next((field for field in self.fields(battle, actor)
                      if field.component_id == code), None)
        if field is None:
            raise ActionError("序曲必须选择本人所在的一片战斗演舞曲。")
        return field

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.fields(battle, actor):
            return False, "本人当前不在自己的战斗演舞曲内。"
        if payload and "option_code" in payload:
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        fields = self.fields(battle, actor)
        return {"cells": positions_to_dict([cell for field in fields
                                            for cell in field.affected_cells(battle)]),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": False,
                              "prompt": "选择当前所在的战斗演舞曲。",
                              "options": [{"code": field.component_id,
                                           "label": f"舞曲{index + 1}（余{field.owner_turns_left}本人轮）"}
                                          for index, field in enumerate(fields)]}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "option_code": field.component_id} for field in self.fields(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            field = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        available = max(0, 3 - actor.attacks_used)
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if _present(enemy) and battle.unit_can_be_selected(enemy, actor=actor)[0]
                   and battle.unit_target_in_range_and_line(actor, enemy, actor.targeting_range())]
        immediate = min(available, len(enemies)) * 75.0
        sustain = 60.0 if field.owner_turns_left <= 1 else 24.0
        return immediate + sustain if immediate else (sustain if field.owner_turns_left <= 1 else -1000.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        field = self.selected(battle, actor, payload)
        field.expand(battle)
        for status in tuple(actor.statuses):
            if isinstance(status, LevOvertureAttackStatus):
                actor.remove_status(status, battle)
        actor.add_status(LevOvertureAttackStatus(field), source=actor)
        battle.log_public_event(f"{actor.name} 扩大战斗演舞曲，延长两轮并在舞曲内可普攻三次。",
                                source=actor)


class JupiterBoundStatus(StatusEffect):
    def __init__(self, field: BattleDanceField) -> None:
        super().__init__("木星禁离", "直到本人下回合结束前不能离开命中的战斗演舞曲。",
                         duration=1, tick_scope="owner_turn_end")
        self.field = field

    def allows_unit_position(self, battle: Battle, unit: Unit, position: Position) -> bool:
        if (unit is not self.owner or self.field not in battle.field_effects
                or not self.field.contains(battle, unit)):
            return True
        return any(cell in self.field.cells for cell in battle.unit_cells_at(unit, position))

    def on_before_move(self, battle: Battle, ctx: MoveContext) -> None:
        if ctx.unit is self.owner and self.field in battle.field_effects and self.field.contains(battle, ctx.unit):
            if not any(cell in self.field.cells for cell in battle.unit_cells_at(ctx.unit, ctx.end)):
                ctx.cancelled = True
                ctx.reason = "木星禁离：不能离开战斗演舞曲。"


class JupiterSkill(Skill):
    ai_payload_value_owned = True

    def __init__(self) -> None:
        super().__init__("jupiter", "木星",
                         "2本人轮一次：对同处战斗演舞曲的敌人造成固定6伤并令其不能离区至下个本人轮末。",
                         cooldown_turns=2, target_mode="self")

    def shared_fields(self, battle: Battle, actor: Unit) -> list[BattleDanceField]:
        return dance_fields(battle, actor)

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        fields = self.shared_fields(battle, actor)
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and any(field.contains(battle, unit) for field in fields)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (False, "本人不在战斗演舞曲内。") if ok and not self.shared_fields(battle, actor) else (ok, reason)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for field in self.shared_fields(battle, actor)
                                            for cell in field.affected_cells(battle)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": False}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return self.targets(battle, actor)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        return sum(min(unit.current_hp, 6) * 55 + 35 for unit in self.targets(battle, actor)) - 15

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return bool(self.targets(battle, actor))

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        fields = self.shared_fields(battle, actor)
        for target in self.targets(battle, actor):
            result = battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=0, raw_damage=6,
                is_skill=True, action_name=self.name, tags={"skill", self.code},
            ))
            if result.actual_damage > 0 and target.alive:
                field = next(field for field in fields if field.contains(battle, target))
                target.add_status(JupiterBoundStatus(field), source=actor)
