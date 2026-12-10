"""R052 Black Flame Dragon: declared areas, public coins and ultimate reset."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, Skill, Trait, Unit
from wujiang.tactical.heroes.ai_candidate_plan import RANKED_CANDIDATES
from wujiang.tactical.heroes.common import match_payload_pattern, pattern_selection_preview, positions_to_dict
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.area_guard import MultiCellAreaDamageGuardTrait
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit) -> bool:
    return unit.alive and not unit.banished and unit.position is not None


class BlackFlameAreaSkill(Skill):
    ai_heuristic_attack_scale = 1.0
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_candidate_plan = RANKED_CANDIDATES
    target_cells_are_geometry_only = True
    size = 4

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, self.size, self.size)

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, f"declared_{self.code}_cells")
        return declared or match_payload_pattern(payload, self.patterns(battle, actor))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen(battle, actor, payload), ignore=actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {f"declared_{self.code}_cells": positions_to_dict(self.chosen(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_prefilter_score(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any], shared: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def score_cells(self, battle: Battle, actor: Unit, cells: list[Position],
                    *, half_shield: bool = False, require_positive: bool = True) -> float:
        value = -8.0
        has_enemy = False
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            power = actor.stat("attack") + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
            if half_shield and target.total_shields():
                power = max(0.0, power - 1)
            raw = min(target.current_hp, battle.damage_rule.calculate_damage(power, target.stat("defense")))
            impact = raw * 100.0 if half_shield or not target.total_shields() else 25.0
            if target.player_id == actor.player_id:
                value -= impact * 1.5
            else:
                value += impact
                has_enemy |= impact > 0
        return value if not require_positive or (has_enemy and value > 0) else -1000.0

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            return self.score_cells(battle, actor, self.chosen(battle, actor, payload))
        except (ActionError, TypeError, ValueError):
            return -1000.0

    def apply_damage(self, battle: Battle, actor: Unit, cells: list[Position],
                     *, half_shield: bool = False) -> None:
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
                action_name=self.name, half_ignore_shield=half_shield,
                area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        self.apply_damage(battle, actor, self.chosen(battle, actor, payload))


class BlackFlameBombSkill(BlackFlameAreaSkill):
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__("black_flame_bomb", "黑炎弹", "大招：范内选择4×4区域，按攻造成半破魔伤害。",
                         max_uses_per_battle=1, target_mode="cell")

    def half_ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                        payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            return self.score_cells(battle, actor, self.chosen(battle, actor, payload), half_shield=True)
        except (ActionError, TypeError, ValueError):
            return -1000.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        self.apply_damage(battle, actor, self.chosen(battle, actor, payload), half_shield=True)


class TotalExterminationSkill(BlackFlameAreaSkill):
    size = 6
    ai_r12_direct_return = True

    def __init__(self) -> None:
        super().__init__("total_extermination", "Total EXtermination",
                         "本人轮一次：范内声明区域并公开投2枚硬币；两正6×6，一正3×3，零正不发动且魔-1.5。",
                         max_uses_per_turn=1, target_mode="cell")

    @staticmethod
    def small_cells(battle: Battle, large: list[Position]) -> list[Position]:
        if not large:
            return []
        xs, ys = [cell.x for cell in large], [cell.y for cell in large]
        start_x = min(xs) + max(0, (max(xs) - min(xs) - 2) // 2)
        start_y = min(ys) + max(0, (max(ys) - min(ys) - 2) // 2)
        declared = set(large)
        return [Position(x, y) for x in range(start_x, start_x + 3)
                for y in range(start_y, start_y + 3) if Position(x, y) in declared]

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            large = self.chosen(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        large_score = self.score_cells(battle, actor, large, require_positive=False)
        small_score = self.score_cells(battle, actor, self.small_cells(battle, large), require_positive=False)
        value = 0.25 * large_score + 0.5 * small_score - 25.0
        return value if value > 0 else -1000.0

    def ai_direct_effect_score(self, battle: Battle, actor: Unit,
                               payload: dict[str, Any]) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def ai_r12_effect_override(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                                services: Any, profile: Any) -> float:
        return self.ai_payload_value(battle, actor, payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        large = self.chosen(battle, actor, payload)
        if direct_scoring():
            small = self.small_cells(battle, large)
            large_targets = {unit.unit_id: unit for unit in battle.effect_units_at_cells(large, ignore=actor)}
            small_targets = {unit.unit_id: unit for unit in battle.effect_units_at_cells(small, ignore=actor)}
            for target in {**large_targets, **small_targets}.values():
                rows = []
                protected = any(isinstance(trait, MultiCellAreaDamageGuardTrait) for trait in target.traits)
                for size_targets, cells, weight in ((large_targets, large, 0.25), (small_targets, small, 0.5)):
                    if target.unit_id in size_targets:
                        bonus = 0 if protected else max(0, battle.unit_hit_count_for_cells(target, cells) - 1)
                        rows.append((bonus, weight))
                probability = sum(weight for _, weight in rows)
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
                    action_name=self.name, forecast_hit_probability=probability,
                    forecast_attack_changes=tuple((bonus, weight / probability) for bonus, weight in rows),
                    tags={"skill", self.code},
                ))
            actor.spend_mana(0.25 * min(1.5, actor.current_mana))
            return
        flips = [battle.roll_chance(0.5, action_name="Total EXtermination硬币",
                                    beneficiary_player_id=actor.player_id) for _ in range(2)]
        heads = sum(flips)
        battle.log_public_event(f"{actor.name} 的 Total EXtermination 两枚硬币："
                                f"{'正' if flips[0] else '反'}、{'正' if flips[1] else '反'}。", source=actor)
        if heads == 0:
            lost = actor.spend_mana(1.5)
            battle.log_public_event(f"{actor.name} 的 Total EXtermination 未发动，魔-{lost:g}。", source=actor)
            return
        cells = large if heads == 2 else self.small_cells(battle, large)
        self.apply_damage(battle, actor, cells)


class BlackFlameGaleSkill(BlackFlameAreaSkill):
    size = 0
    is_displacement_skill = True

    def moves_owner_on_use(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any] | None) -> bool:
        return False

    def __init__(self) -> None:
        super().__init__("black_flame_gale", "烈风", "本人轮一次；身前2×3伤害，被击中或挡住者尽量推出区域。",
                         max_uses_per_turn=1, target_mode="cell")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        value = super().ai_payload_value(battle, actor, payload)
        if value > 0 and battle.field_effects:
            from wujiang.tactical.heroes.ancient_orc import roar_invalidates_candidate

            if roar_invalidates_candidate(battle, actor, self, payload):
                return -1000.0
        return value

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        body = battle.unit_cells(actor)
        left, right = min(c.x for c in body), max(c.x for c in body)
        top, bottom = min(c.y for c in body), max(c.y for c in body)
        patterns = []
        for direction in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            dx, dy = direction
            edge = ([Position(right, y) for y in range(top, bottom + 1)] if dx > 0 else
                    [Position(left, y) for y in range(top, bottom + 1)] if dx < 0 else
                    [Position(x, bottom) for x in range(left, right + 1)] if dy > 0 else
                    [Position(x, top) for x in range(left, right + 1)])
            cells = [cell.offset(dx * step, dy * step) for step in range(1, 4) for cell in edge]
            valid = [cell for cell in cells if battle.in_bounds(cell)]
            if valid:
                patterns.append(valid)
        return patterns

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen(battle, actor, payload)
        affected = battle.effect_units_at_cells(cells, ignore=actor)
        pushed: list[Unit] = []
        for target in affected:
            result = battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
                action_name=self.name, area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))
            if (not result.cancelled or result.shield_consumed) and not target.skill_non_damage_effects_blocked():
                pushed.append(target)
        area = set(cells)
        dx = (1 if min(c.x for c in cells) > max(c.x for c in battle.unit_cells(actor)) else
              -1 if max(c.x for c in cells) < min(c.x for c in battle.unit_cells(actor)) else 0)
        dy = (1 if min(c.y for c in cells) > max(c.y for c in battle.unit_cells(actor)) else
              -1 if max(c.y for c in cells) < min(c.y for c in battle.unit_cells(actor)) else 0)
        for target in pushed:
            if not _present(target) or not any(c in area for c in battle.unit_cells(target)):
                continue
            for distance in range(1, max(battle.width, battle.height) + 1):
                destination = target.position.offset(dx * distance, dy * distance)
                if not battle.in_bounds(destination):
                    break
                if any(c in area for c in battle.unit_cells_at(target, destination)):
                    continue
                if battle.can_place_unit(target, destination, ignore=target, mover=target):
                    try:
                        battle.move_unit(target, destination, via_skill=True, forced=True,
                                         max_distance=distance, ignore_units=True, tags={self.code})
                        break
                    except ActionError:
                        continue


class BlackFlameUltimateReset(Trait):
    def __init__(self) -> None:
        super().__init__("普攻重置大招", "每次普攻完成后重置全部已使用大招。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                                 damage_contexts: list[DamageContext], missed: bool) -> None:
        if actor is not self.owner:
            return
        reset = []
        for skill in actor.skills:
            if skill.is_ultimate and skill.uses_this_battle:
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
                reset.append(skill.name)
        if reset:
            battle.log_public_event(f"{actor.name} 普攻后重置大招：{'、'.join(reset)}。", source=actor)
