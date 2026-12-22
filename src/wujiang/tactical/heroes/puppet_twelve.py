"""R307: independent same-name puppets sharing their original's mana pool."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, Stats, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    PassiveProtectionSkill, ShensuSkill, payload_direction, payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.kanzaki import SummonFollowerSkill
from wujiang.tactical.heroes.mechanics.clone_split import link_clone_health
from wujiang.tactical.heroes.mechanics.next_five_geometry import ALL_DIRECTIONS, square_around_cells


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _root(battle: Battle, actor: Unit) -> Unit | None:
    root_id = getattr(actor, "puppet_root_id", actor.unit_id)
    return battle.units.get(root_id)


def _copy_count(battle: Battle, actor: Unit) -> int:
    root = _root(battle, actor)
    return sum(_present(unit) and getattr(unit, "puppet_root_id", None) == root.unit_id
               for unit in battle.all_units()) if root is not None else 0


class PuppetCounterTrait(Trait):
    def __init__(self) -> None:
        super().__init__("傀儡计数点", "每有一名己方同名单位被破坏，此单位取得一个公开计数点。")
        self.points = 0

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if (not _present(owner) or destroyed_unit is owner
                or destroyed_unit.player_id != owner.player_id
                or destroyed_unit.name != owner.name):
            return
        self.points += 1
        battle.log_public_event(f"{owner.name} 因同名傀儡被破坏，傀儡计数点达到{self.points}。",
                                source=owner, target=destroyed_unit)

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        result = super().to_public_dict(battle)
        result["puppet_points"] = self.points
        return result


def _counter(actor: Unit) -> PuppetCounterTrait:
    return next(trait for trait in actor.traits if isinstance(trait, PuppetCounterTrait))


class PuppetCopyUnit(AbstractHero):
    hero_code = "puppet_twelve_copy"
    hero_name = "机关傀儡12号"
    role = "法师"
    attribute = "暗"
    race = "灵体"
    level = 7
    base_stats = Stats(attack=2, defense=4, speed=2, attack_range=1, mana=4)
    raw_skill_text = "保护 神速 傀儡制造 粗人意料！ 傀儡之墙 傀儡的诅咒 傀儡的摇曳"
    raw_trait_text = "己方同名单位破坏时获得傀儡计数点；与本体共用魔"

    def __init__(self, player_id: int, root: Unit) -> None:
        self.hero_name = root.name
        self.hero_title = root.title
        self.puppet_root_id = root.unit_id
        self.base_stats = Stats(attack=root.base_stats.attack, defense=root.base_stats.defense,
                                speed=root.base_stats.speed, attack_range=root.base_stats.attack_range,
                                mana=root.base_stats.mana)
        super().__init__(player_id, is_summon=True)
        self.current_hp = root.current_hp
        self.current_mana = root.current_mana

    @property
    def current_mana(self) -> float:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        root = battle.units.get(self.puppet_root_id) if battle is not None else None
        return root.current_mana if root is not None else self.__dict__.get("_own_mana", 0.0)

    @current_mana.setter
    def current_mana(self, value: float) -> None:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        root = battle.units.get(self.puppet_root_id) if battle is not None else None
        if root is not None:
            root.current_mana = value
        else:
            self.__dict__["_own_mana"] = value

    def build_skills(self) -> list[Skill]:
        return [PassiveProtectionSkill(), ShensuSkill(), PuppetCreateSkill(),
                PuppetSurpriseSkill(), PuppetWallSkill(), PuppetCurseSkill(), PuppetSwaySkill()]

    def build_traits(self) -> list[Trait]:
        return [PuppetCounterTrait()]


class PuppetCreateSkill(SummonFollowerSkill):
    """One extra free cast per owner turn, then ordinary paid 0.5-mana casts."""
    public_summon_type = PuppetCopyUnit

    ai_nonhostile_throttle_exempt = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "puppet_create"
        self.name = "傀儡制造"
        self.description = "5×5内召一个完整同名傀儡，共用本体魔；每本人轮一次额外免费。"
        self.mana_cost = 0.5
        self.max_uses_per_turn = None
        self.last_free_turn = -1

    def _free(self, battle: Battle) -> bool:
        return self.last_free_turn != battle.turn_number

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self._free(battle) else 0.5

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        free = self._free(battle)
        super().prepay_resources(battle, actor, payload)
        if free:
            self.last_free_turn = battle.turn_number

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        root = _root(battle, actor)
        if root is None or not root.alive:
            return []
        probe = PuppetCopyUnit(actor.player_id, root)
        body = battle.unit_cells(actor)
        return [cell for y in range(battle.height) for x in range(battle.width)
                if (cell := Position(x, y)) not in body
                and any(abs(cell.x - part.x) <= 2 and abs(cell.y - part.y) <= 2 for part in body)
                and battle.can_place_unit(probe, cell)]

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = super().preview(battle, actor)
        result["free_use_available"] = self._free(battle)
        result["mana_cost"] = self.mana_cost_for_payload(battle, actor, {})
        return result

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        base = super().ai_payload_value(battle, actor, payload)
        if base <= -1000:
            return base
        count = _copy_count(battle, actor)
        return base - 15.0 * count - 16.0 * self.mana_cost_for_payload(battle, actor, payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的傀儡制造落格已失效。", source=actor)
            return
        root = _root(battle, actor)
        assert root is not None
        child = PuppetCopyUnit(actor.player_id, root)
        battle.summon_unit(child, cell, summoner=root)
        battle.log_public_event(f"{actor.name} 召出共享魔力的同名傀儡。", source=actor, target=child)


class PuppetSurpriseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    power = 4

    def __init__(self) -> None:
        super().__init__("puppet_surprise", "粗人意料！",
                         "破坏自身，对周围一圈的敌我单位各按攻4结算技能伤害。",
                         target_mode="self")

    def directly_damages_on_use(self) -> bool:
        return True

    def queued_payload_metadata(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> dict[str, Any]:
        return {"attack_power": self.power,
                "declared_area_cells": positions_to_dict(self.get_target_cells_for_payload(battle, actor, {}))}

    def ai_attack_power(self, battle: Battle, actor: Unit, payload: dict[str, Any],
                        target: Unit, cells: list[Position]) -> float:
        return self.power + max(0, battle.unit_hit_count_for_cells(target, cells) - 1)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        if "declared_area_cells" in payload:
            return battle.payload_positions(payload, "declared_area_cells")
        body = battle.unit_cells(actor)
        return [cell for cell in square_around_cells(battle, body, radius=1) if cell not in body]

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return self.get_target_units_for_payload(battle, actor, {})

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.get_target_cells_for_payload(battle, actor, payload), ignore=actor)

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.get_target_cells_for_payload(battle, actor, {})
        return {"cells": positions_to_dict(cells),
                "target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells, ignore=actor)],
                "secondary_cells": positions_to_dict(battle.unit_cells(actor)), "requires_target": False}

    def _hit(self, battle: Battle, actor: Unit, unit: Unit, cells: list[Position]) -> DamageContext:
        return battle.resolve_damage(DamageContext(
            source=actor, target=unit, attack_power=self.power, is_skill=True,
            area_cell_hits=battle.unit_hit_count_for_cells(unit, cells),
            action_name=self.name, tags={"skill", self.code},
        ))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        from wujiang.tactical.rooms.ai_damage_probes import DamageProbeService
        from wujiang.tactical.rooms.ai_probe import ai_probe_rollback

        if not actor.is_summon:
            return -1000.0 if any(_present(unit) and unit.player_id == actor.player_id
                                 and unit is not actor and not unit.is_summon for unit in battle.all_units()) else -200.0
        score = -38.0
        cells = self.get_target_cells_for_payload(battle, actor, {})
        targets = battle.effect_units_at_cells(cells, ignore=actor)
        if not any(unit.player_id != actor.player_id for unit in targets):
            return score
        with ai_probe_rollback(battle):
            try:
                battle.resolving_action = battle.build_queued_action({
                    **payload, "type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                })
            except ActionError:
                return -1000.0
            for unit in targets:
                if not _present(unit):
                    continue
                hp = unit.current_hp
                friendly = unit.player_id == actor.player_id
                ctx = self._hit(battle, actor, unit, cells)
                damage = min(hp, max(0.0, ctx.actual_damage))
                value = damage * (110.0 if friendly else 95.0) + DamageProbeService.non_hp_damage_value(unit, ctx)
                score += -value if friendly else value
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        for unit in battle.effect_units_at_cells(cells, ignore=actor):
            if _present(unit):
                self._hit(battle, actor, unit, cells)
        if actor.alive:
            actor.current_hp = 0.0
            actor.alive = False
            battle.cleanup_dead_units()
            battle.log_public_event(f"{actor.name} 发动粗人意料后被破坏。", source=actor)


class PuppetWallSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_complete_direction_payloads = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("puppet_wall", "傀儡之墙", "本场一次：选择方向，在连续五格各复制一个同名傀儡。",
                         max_uses_per_battle=1)
        self.is_ultimate = True

    def patterns(self, battle: Battle, actor: Unit) -> list[tuple[tuple[int, int], list[Position]]]:
        if actor.position is None or (root := _root(battle, actor)) is None:
            return []
        probe = PuppetCopyUnit(actor.player_id, root)
        patterns = []
        for dx, dy in ALL_DIRECTIONS:
            cells = [actor.position.offset(dx * step, dy * step) for step in range(1, 6)]
            if all(battle.can_place_unit(probe, cell) for cell in cells):
                patterns.append(((dx, dy), cells))
        return patterns

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        direction = payload_direction(payload)
        for candidate, cells in self.patterns(battle, actor):
            if candidate == direction:
                return cells
        raise ActionError("傀儡之墙需要连续五个合法直线格。")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有可完整放置五个傀儡的直线。"
        if payload is not None and "direction" in payload:
            try:
                self.selected(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        return {"cells": [], "target_unit_ids": [],
                "secondary_cells": positions_to_dict({cell for _, cells in patterns for cell in cells}),
                "requires_target": True, "selection": {"mode": "direction_only",
                "directions": [{"dx": dx, "dy": dy, "label": f"{dx:+d},{dy:+d}"}
                               for (dx, dy), _ in patterns], "prompt": "选择五格傀儡之墙的方向。"}}

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_puppet_wall_cells": positions_to_dict(self.selected(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "direction": {"dx": dx, "dy": dy}} for (dx, dy), _ in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.selected(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        near = sum(min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=8) <= 3
                   for cell in cells)
        return 28.0 + 10.0 * near - 14.0 * _copy_count(battle, actor)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = battle.payload_positions(payload, "declared_puppet_wall_cells")
        if not cells:
            cells = self.selected(battle, actor, payload)
        root = _root(battle, actor)
        if root is None or any(not battle.can_place_unit(PuppetCopyUnit(actor.player_id, root), cell)
                               for cell in cells):
            battle.log_public_event(f"{actor.name} 的傀儡之墙落格已失效。", source=actor)
            return
        for cell in cells:
            copy = PuppetCopyUnit(actor.player_id, root)
            copy.is_unit_copy = True
            copy.sync_health_with_source = True
            battle.summon_unit(copy, cell, summoner=root)
            link_clone_health(battle, actor, copy)
        battle.log_public_event(f"{actor.name} 在直线五格造出傀儡之墙。", source=actor)


class PuppetCurseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    is_displacement_skill = True
    target_cells_are_geometry_only = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("puppet_curse", "傀儡的诅咒",
                         "本场一次：把场上双方全部其他同名单位移到自己周围的不同合法格。",
                         max_uses_per_battle=1, target_mode="cell")
        self.is_ultimate = True

    def _all_named_units(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units() if unit is not actor and _present(unit)
                and unit.name == actor.name]

    def units(self, battle: Battle, actor: Unit) -> list[Unit]:
        """Only public/selectable units may appear in player or AI choices."""
        return [unit for unit in self._all_named_units(battle, actor)
                if unit.player_id == actor.player_id or battle.unit_can_be_selected(unit, actor=actor)[0]]

    def candidates(self, battle: Battle, actor: Unit) -> dict[str, list[Position]]:
        if actor.position is None:
            return {}
        body = set(battle.unit_cells(actor))
        nearby = set(square_around_cells(battle, body, radius=1)) - body
        return {unit.unit_id: sorted((cell for cell in nearby
                                     if battle.can_place_unit(unit, cell, mover=unit)),
                                    key=lambda cell: (cell.y, cell.x))
                for unit in self.units(battle, actor)}

    def _assignment(self, battle: Battle, actor: Unit) -> list[tuple[Unit, Position]]:
        candidates = self.candidates(battle, actor)
        units = sorted(self.units(battle, actor), key=lambda unit: len(candidates[unit.unit_id]))
        if not units or len(units) > 8:
            return []
        selected: list[tuple[Unit, Position]] = []
        occupied: set[Position] = set()

        def search(index: int) -> bool:
            if index == len(units):
                return True
            unit = units[index]
            for cell in candidates[unit.unit_id]:
                if cell in occupied:
                    continue
                occupied.add(cell)
                selected.append((unit, cell))
                if search(index + 1):
                    return True
                selected.pop()
                occupied.remove(cell)
            return False

        return selected if search(0) else []

    def placements(self, battle: Battle, actor: Unit,
                   payload: dict[str, Any]) -> list[tuple[Unit, Position]]:
        raw = payload.get("placements")
        units = {unit.unit_id: unit for unit in self.units(battle, actor)}
        candidates = self.candidates(battle, actor)
        if not isinstance(raw, list) or len(raw) != len(units) or not units:
            raise ActionError("诅咒必须为场上全部其他同名单位逐一选择落格。")
        result: list[tuple[Unit, Position]] = []
        occupied: set[Position] = set()
        seen: set[str] = set()
        for item in raw:
            if not isinstance(item, dict) or item.get("x") is None or item.get("y") is None:
                raise ActionError("诅咒落格格式无效。")
            unit_id = str(item.get("id") or "")
            cell = Position(int(item["x"]), int(item["y"]))
            if unit_id in seen or cell in occupied or cell not in candidates.get(unit_id, []):
                raise ActionError("诅咒的单位和落格不能重复且必须合法。")
            seen.add(unit_id)
            occupied.add(cell)
            result.append((units[unit_id], cell))
        return result

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self._assignment(battle, actor):
            return False, "无法把全部同名单位安置在自己周围。"
        if payload is not None and "placements" in payload:
            try:
                self.placements(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        candidates = self.candidates(battle, actor)
        return {"cells": positions_to_dict({cell for cells in candidates.values() for cell in cells}),
                "target_unit_ids": list(candidates), "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "unit_cells", "min_targets": len(candidates),
                              "max_targets": len(candidates),
                              "candidates": [{"id": unit_id, "cells": positions_to_dict(cells)}
                                             for unit_id, cells in candidates.items()]}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        self.placements(battle, actor, payload)
        return self._all_named_units(battle, actor)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return [cell for _, cell in self.placements(battle, actor, payload)]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_puppet_curse_placements": [
            {"id": unit.unit_id, "x": cell.x, "y": cell.y}
            for unit, cell in self.placements(battle, actor, payload)]}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        placements = self._assignment(battle, actor)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "placements": [{"id": unit.unit_id, "x": cell.x, "y": cell.y}
                                for unit, cell in placements]}] if placements else []

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            placements = self.placements(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        return sum((18.0 if unit.player_id == actor.player_id else 32.0)
                   + 3.0 * battle.distance_between_units(actor, unit)
                   for unit, _ in placements) - 40.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        raw = list(payload.get("declared_puppet_curse_placements") or payload.get("placements") or [])
        occupied = {Position(int(item["x"]), int(item["y"])) for item in raw}
        body = set(battle.unit_cells(actor))
        nearby = sorted(set(square_around_cells(battle, body, radius=1)) - body,
                        key=lambda cell: (cell.y, cell.x))
        selected = {str(item.get("id") or "") for item in raw}
        for hidden in self._all_named_units(battle, actor):
            if hidden.unit_id in selected:
                continue
            landing = next((cell for cell in nearby if cell not in occupied
                            and battle.can_place_unit(hidden, cell, mover=hidden)), None)
            if landing is None:
                battle.log_public_event(f"{actor.name} 的傀儡诅咒周围落格不足，未移动任何单位。",
                                        source=actor)
                return
            raw.append({"id": hidden.unit_id, "x": landing.x, "y": landing.y})
            occupied.add(landing)
        for item in raw:
            target = battle.units.get(str(item.get("id") or ""))
            cell = Position(int(item["x"]), int(item["y"]))
            if not _present(target) or target.name != actor.name:
                continue
            checked = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                             is_hostile=target.player_id != actor.player_id,
                                             damage_target=False, tags={"skill", self.code, "movement"})
            if checked.cancelled or checked.target.skill_non_damage_effects_blocked():
                continue
            try:
                battle.move_unit(checked.target, cell, via_skill=True, forced=True,
                                 allow_anywhere=True, tags={self.code, "movement"})
            except ActionError:
                battle.log_public_event(f"{target.name} 的诅咒落格已失效。", source=actor, target=target)


class PuppetSwaySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("puppet_sway", "傀儡的摇曳",
                         "移除本人4个傀儡计数点，重置本人所有大招。", target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if _counter(actor).points >= 4 else (False, "需要4个傀儡计数点。")

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        spent = sum(skill.uses_this_battle > 0 for skill in actor.skills if skill.is_ultimate)
        return 34.0 * spent - 20.0 if _counter(actor).points >= 4 and spent else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        counter = _counter(actor)
        counter.points -= 4
        reset = []
        for skill in actor.skills:
            if skill.is_ultimate:
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
                reset.append(skill.name)
        battle.log_public_event(f"{actor.name} 消耗4个傀儡计数点，重置{'、'.join(reset)}。", source=actor)
