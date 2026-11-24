"""R214 太刀斩。猿之助: five separately budgeted blade techniques."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HealContext, Position, QueuedAction,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


BLADE_CODES = frozenset({"rose_cut", "thorn_cut", "lily_cut", "bellflower_cut", "wind_demon_cut"})
DIRECTIONS = ((-1, -1), (-1, 0), (-1, 1), (0, -1),
              (0, 1), (1, -1), (1, 0), (1, 1))


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class BladeCadence(Trait):
    """Each named slash has one extra free use; enemy chains fund next-turn evade."""

    def __init__(self) -> None:
        super().__init__("五花斩术", "五斩术各有一次额外免费减威使用；受敌连锁转为下轮免费回避。")
        self.free_used: dict[str, int] = {}
        self.pending_evades = 0
        self.evades_this_turn = 0

    def extra_turn_skill_use_available(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        if actor is not self.owner:
            return False
        if skill.code in BLADE_CODES:
            return self.free_used.get(skill.code) != battle.turn_number
        return skill.code == "evasion" and self.evades_this_turn > 0

    def consume_extra_turn_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if skill.code in BLADE_CODES:
            self.free_used[skill.code] = battle.turn_number
        elif skill.code == "evasion" and self.evades_this_turn > 0:
            self.evades_this_turn -= 1

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.evades_this_turn = self.pending_evades
        self.pending_evades = 0

    def on_action_chained(self, battle: Battle,
                          declared_action: QueuedAction, reaction: QueuedAction) -> None:
        owner = self.owner
        if (owner is None or declared_action.actor_id != owner.unit_id
                or reaction.actor_id == owner.unit_id or declared_action.action_type != "skill"
                or declared_action.payload.get("skill_code") not in BLADE_CODES):
            return
        reactor = battle.units.get(reaction.actor_id)
        if reactor is None or reactor.player_id == owner.player_id:
            return
        self.pending_evades += 1
        battle.log_public_event(f"{owner.name} 的斩术被敌方连锁，下轮免费回避+1。", source=owner)


class BladeMagicPierceTrait(Trait):
    """The five named slashes implement this source trait on their own damage contexts."""

    def __init__(self) -> None:
        super().__init__("斩术无视魔免", "本人所有斩术伤害均无视魔法免疫。")


def _cadence(actor: Unit) -> BladeCadence:
    result = next((trait for trait in actor.traits if isinstance(trait, BladeCadence)), None)
    if result is None:
        raise ActionError("猿之助的斩术次数特性未装配。")
    return result


class LostSkillStatus(StatusEffect):
    def __init__(self, skill_code: str, skill_name: str) -> None:
        super().__init__("玫瑰封技", f"【{skill_name}】至下次本人轮末不可用。",
                         duration=1, tick_scope="owner_turn_end")
        self.skill_code = skill_code

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, f"【{skill.name}】被玫瑰封住。") if skill.code == self.skill_code else (False, "")


class NoRecoveryStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("蔷薇禁回", "至下次本人轮末不能回血或回魔。",
                         duration=1, tick_scope="owner_turn_end")

    def on_before_heal(self, battle: Battle, ctx: HealContext) -> None:
        if ctx.target is self.owner and ctx.amount > 0:
            ctx.cancelled = True
            ctx.reason = "蔷薇斩使该单位暂时不能回复。"

    def modify_mana_gain_amount(self, amount: float) -> float:
        return 0.0 if amount > 0 else amount


class BladeSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    is_displacement_skill = False

    def __init__(self, code: str, name: str, description: str) -> None:
        super().__init__(code, name, description, mana_cost=1,
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        raise NotImplementedError

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        cached = battle.payload_positions(payload, "declared_blade_cells")
        return cached or match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有合法的斩术范围。"
        if payload and "cells" in payload:
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        covered = {cell for pattern in patterns for cell in pattern}
        result = pattern_selection_preview(patterns)
        result.update({"target_unit_ids": [unit.unit_id for unit in battle.enemy_units(actor.player_id)
                                           if _present(unit) and any(
                                               cell in battle.unit_cells(unit)
                                               for cell in covered)],
                       "secondary_cells": [], "requires_target": True,
                       "free_uses_remaining": int(_cadence(actor).extra_turn_skill_use_available(
                           battle, actor, self))})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self.chosen(battle, actor, payload))
                if _present(unit) and unit.player_id != actor.player_id]

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_blade_cells": positions_to_dict(self.chosen(battle, actor, payload)),
                "declared_blade_target_ids": [unit.unit_id for unit in
                                              self.get_target_units_for_payload(battle, actor, payload)],
                "declared_blade_power": max(0.0, actor.stat("attack") -
                    int(_cadence(actor).extra_turn_skill_use_available(battle, actor, self)))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "cells": positions_to_dict(pattern)} for pattern in self.patterns(battle, actor)]
        return sorted(payloads, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:24]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            targets = self.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        power = max(0.0, actor.stat("attack") - int(
            _cadence(actor).extra_turn_skill_use_available(battle, actor, self)))
        score = sum(min(target.current_hp, battle.damage_rule.calculate_damage(
            power, target.stat("defense"))) * 90.0 + 10.0 for target in targets)
        return score - self.mana_cost_for_payload(battle, actor, payload) * 12.0 - 8.0 if targets else -1000.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def after_hit(self, battle: Battle, actor: Unit, target: Unit) -> None:
        return None

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = set(self.chosen(battle, actor, payload))
        power = float(payload.get("declared_blade_power", actor.stat("attack")))
        for unit_id in payload.get("declared_blade_target_ids", []):
            target = battle.units.get(unit_id)
            if not _present(target) or not any(cell in cells for cell in battle.unit_cells(target)):
                continue
            result = battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=power, is_skill=True,
                action_name=self.name, ignore_magic_immunity=True, tags={"skill", self.code},
            ))
            if not result.cancelled and result.actual_damage > 0 and _present(target):
                self.after_hit(battle, actor, target)


class RoseCut(BladeSkill):
    def __init__(self) -> None:
        super().__init__("rose_cut", "神斩。玫瑰", "周围一周技能伤；命中者随机封一技能至下轮末。")
        self.target_mode = "self"

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        patterns = self.patterns(battle, actor)
        return patterns[0] if patterns else []

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["requires_target"] = False
        result.pop("selection", None)
        return result

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        body = set(battle.unit_cells(actor))
        cells = [actor.position.offset(dx, dy) for dx, dy in DIRECTIONS]
        return [[cell for cell in cells if battle.in_bounds(cell) and cell not in body]]

    def after_hit(self, battle: Battle, actor: Unit, target: Unit) -> None:
        choices = list(target.skills)
        if not choices:
            return
        index = 0 if getattr(battle, "_ai_probe_active", False) else battle.roll_die(
            len(choices), action_name="玫瑰随机封技", beneficiary_player_id=actor.player_id) - 1
        chosen = choices[index]
        target.add_status(LostSkillStatus(chosen.code, chosen.name), source=actor)
        battle.log_public_event(f"{target.name} 的【{chosen.name}】被玫瑰暂时封住。",
                                source=actor, target=target)


class ThornCut(BladeSkill):
    def __init__(self) -> None:
        super().__init__("thorn_cut", "魔斩。蔷薇", "直线四格技能伤；命中者至下轮末不能回复。")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        return [[cell for step in range(1, 5)
                 if battle.in_bounds(cell := actor.position.offset(dx * step, dy * step))]
                for dx, dy in DIRECTIONS]

    def after_hit(self, battle: Battle, actor: Unit, target: Unit) -> None:
        target.add_status(NoRecoveryStatus(), source=actor)
        battle.log_public_event(f"{target.name} 被蔷薇暂时禁止回复。", source=actor, target=target)


class LilyCut(BladeSkill):
    def __init__(self) -> None:
        super().__init__("lily_cut", "天斩。百合", "选2×2技能伤；使用后公开随机回魔1或回血1/4。")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [cells for cells in remote_rectangle_patterns(battle, actor, 2, 2)
                if len(cells) == 4]

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        super().execute(battle, actor, payload)
        mana = True if getattr(battle, "_ai_probe_active", False) else battle.roll_chance(
            0.5, action_name="百合随机回复", beneficiary_player_id=actor.player_id)
        if mana:
            gained = actor.gain_mana(1)
            battle.log_public_event(f"{actor.name} 的百合回复魔 {gained:g}。", source=actor)
        else:
            battle.heal(HealContext(source=actor, target=actor, amount=0.25,
                                    action_name="百合回复生命"))


class BellflowerCut(BladeSkill):
    def __init__(self) -> None:
        super().__init__("bellflower_cut", "地斩。铃兰", "任选范内三格技能伤，不可回避。")

    def legal_cells(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        body = set(battle.unit_cells(actor))
        return [Position(x, y) for y in range(battle.height) for x in range(battle.width)
                if Position(x, y) not in body
                and battle.unit_distance_to_cell(actor, Position(x, y)) <= actor.targeting_range()]

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [list(group) for group in combinations(self.legal_cells(battle, actor), 3)]

    def chosen(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        cached = battle.payload_positions(payload, "declared_blade_cells")
        if cached:
            return cached
        selected = battle.payload_positions(payload, "cells")
        legal = set(self.legal_cells(battle, actor))
        if len(selected) != 3 or len(set(selected)) != 3 or not set(selected) <= legal:
            raise ActionError("铃兰需要从范内选择三个不同格。")
        return selected

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = Skill.can_use(self, battle, actor, payload)
        if not ok:
            return ok, reason
        if len(self.legal_cells(battle, actor)) < 3:
            return False, "范内不足三个合法格。"
        if payload and "cells" in payload:
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.legal_cells(battle, actor)
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in battle.enemy_units(actor.player_id)
                                    if _present(unit) and any(cell in battle.unit_cells(unit) for cell in cells)],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 3, "patterns": []},
                "free_uses_remaining": int(_cadence(actor).extra_turn_skill_use_available(
                    battle, actor, self))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        legal = self.legal_cells(battle, actor)
        enemy_cells = [cell for cell in legal if any(
            cell in battle.unit_cells(unit) for unit in battle.enemy_units(actor.player_id) if _present(unit))]
        if not enemy_cells:
            return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "cells": positions_to_dict(legal[:3])}] if len(legal) >= 3 else []
        patterns = set()
        for count in range(1, min(3, len(enemy_cells)) + 1):
            for targets in combinations(enemy_cells[:9], count):
                filler = [cell for cell in legal if cell not in targets][:3 - count]
                patterns.add(tuple(sorted((*targets, *filler), key=lambda cell: (cell.y, cell.x))))
        payloads = [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "cells": positions_to_dict(cells)} for cells in patterns]
        return sorted(payloads, key=lambda item: self.ai_payload_value(battle, actor, item),
                      reverse=True)[:24]

    def cannot_evade_for_payload(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any]) -> bool:
        return True

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = set(self.chosen(battle, actor, payload))
        power = float(payload.get("declared_blade_power", actor.stat("attack")))
        for unit_id in payload.get("declared_blade_target_ids", []):
            target = battle.units.get(unit_id)
            if _present(target) and any(cell in cells for cell in battle.unit_cells(target)):
                battle.resolve_damage(DamageContext(
                    source=actor, target=target, attack_power=power, is_skill=True,
                    action_name=self.name, ignore_magic_immunity=True, cannot_evade=True,
                    tags={"skill", self.code},
                ))


def _wind_segment(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    if not _present(actor):
        return
    power = float(queued.payload.get("declared_blade_power", actor.stat("attack")))
    cells = set(queued.target_cells)
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if _present(target) and target.player_id != actor.player_id and any(
                cell in cells for cell in battle.unit_cells(target)):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=power, is_skill=True,
                action_name="妖斩。风魔", ignore_magic_immunity=True,
                tags={"skill", "wind_demon_cut"},
            ))


class WindDemonCut(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    is_displacement_skill = True

    def __init__(self) -> None:
        super().__init__("wind_demon_cut", "妖斩。风魔",
                         "选一方向直线移动4格，随后沿该方向各作一次可连锁技能伤害，共两次。",
                         mana_cost=1, max_uses_per_turn=1, target_mode="cell")

    def routes(self, battle: Battle, actor: Unit) -> dict[Position, list[Position]]:
        if actor.position is None:
            return {}
        result = {}
        for dx, dy in DIRECTIONS:
            route = [actor.position.offset(dx * step, dy * step) for step in range(1, 5)]
            if all(battle.can_place_unit(actor, cell, ignore=actor, mover=actor) for cell in route):
                result[route[-1]] = route
        return result

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        routes = self.routes(battle, actor)
        if not routes:
            return False, "没有可直线移动四格的风魔路线。"
        if payload and payload.get("x") is not None and Position(
                int(payload["x"]), int(payload["y"])) not in routes:
            return False, "所选风魔落格不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        routes = self.routes(battle, actor)
        hit_cells = {cell for end, path in routes.items()
                     for cell in (end.offset((path[0].x - actor.position.x) * step,
                                             (path[0].y - actor.position.y) * step)
                                  for step in range(1, actor.targeting_range() + 1))
                     if battle.in_bounds(cell)}
        return {"cells": positions_to_dict(routes),
                "target_unit_ids": [unit.unit_id for unit in battle.enemy_units(actor.player_id)
                                    if _present(unit) and any(cell in hit_cells
                                                              for cell in battle.unit_cells(unit))],
                "secondary_cells": positions_to_dict(sorted(hit_cells, key=lambda cell: (cell.y, cell.x))),
                "requires_target": True,
                "free_uses_remaining": int(_cadence(actor).extra_turn_skill_use_available(
                    battle, actor, self))}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [Position(int(payload["x"]), int(payload["y"]))] if payload.get("x") is not None else []

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_blade_power": max(0.0, actor.stat("attack") -
                    int(_cadence(actor).extra_turn_skill_use_available(battle, actor, self)))}

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": end.x, "y": end.y} for end in self.routes(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        route = self.routes(battle, actor).get(cells[0]) if cells else None
        if route is None:
            return -1000.0
        end = route[-1]
        dx, dy = route[0].x - actor.position.x, route[0].y - actor.position.y
        hit = [end.offset(dx * step, dy * step) for step in range(1, actor.targeting_range() + 1)]
        power = max(0.0, actor.stat("attack") - int(
            _cadence(actor).extra_turn_skill_use_available(battle, actor, self)))
        damage = sum(min(target.current_hp, battle.damage_rule.calculate_damage(
            power, target.stat("defense"))) for target in battle.enemy_units(actor.player_id)
            if _present(target) and any(cell in battle.unit_cells(target) for cell in hit))
        return damage * 180.0 - 8.0 if damage else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        route = self.routes(battle, actor).get(cells[0]) if cells else None
        if route is None:
            battle.log_public_event("妖斩。风魔的直线落格已被堵住。", source=actor)
            return
        dx, dy = route[0].x - actor.position.x, route[0].y - actor.position.y
        battle.move_unit(actor, route[-1], via_skill=True, straight_only=True,
                         max_distance=4, path=route, tags={self.code})
        if actor.position != route[-1]:
            return
        hit = [actor.position.offset(dx * step, dy * step)
               for step in range(1, actor.targeting_range() + 1)
               if battle.in_bounds(actor.position.offset(dx * step, dy * step))]
        targets = [unit for unit in battle.effect_units_at_cells(hit)
                   if unit.player_id != actor.player_id and _present(unit)]
        for index in (1, 2):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"妖斩。风魔第{index}击",
                effect_code="wind_demon_segment", effect_resolver=_wind_segment,
                target_units=targets, target_cells=hit, include_cell_units=False,
                payload={"declared_blade_power": payload.get("declared_blade_power", actor.stat("attack")),
                         "origin_skill_code": self.code},
                segment_index=index, segment_count=2,
            )
