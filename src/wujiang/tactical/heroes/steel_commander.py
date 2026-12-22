"""R389 Steel Commander: owned gunner, two-turn quotas, and spatial control."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, MoveContext,
    Position, Skill, Stats, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    WindowChargeSkill, match_payload_pattern, pattern_selection_preview,
    positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _steel(unit: Unit) -> bool:
    # R389-Q001=b includes heroes, summons, and clones from either side.
    return "钢铁" in unit.name


class SteelGunner(AbstractHero):
    hero_code = "steel_commander_gunner"
    hero_name = "钢铁枪炮手"
    role = "枪炮手"
    attribute = "土"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=3, defense=4, speed=3, attack_range=4, mana=0)
    raw_skill_text = ""
    raw_trait_text = ""

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []


class SteelGunnerSkill(WindowChargeSkill):
    public_summon_type = SteelGunner
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__(
            "steel_gunner", "钢铁枪炮手",
            "每2本人轮最多5次；范内召唤攻3守4速3范4的枪炮手，同源在场最多5只。",
            window_rounds=2, window_uses=5, target_mode="cell",
        )

    def positions(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        gunner = SteelGunner(actor.player_id)
        return [cell for cell in battle.cells_within_distance(actor, actor.targeting_range())
                if battle.can_place_unit(gunner, cell, mover=gunner)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        count = sum(1 for unit in battle.all_units()
                    if _present(unit) and unit.hero_code == SteelGunner.hero_code
                    and unit.summoner_id == actor.unit_id)
        if count >= 5:
            return False, "本将召唤的钢铁枪炮手已达场上五只。"
        positions = self.positions(battle, actor)
        if not positions:
            return False, "范内没有可召唤的落格。"
        if payload and payload.get("x") is not None:
            cell = Position(int(payload["x"]), int(payload["y"]))
            if cell not in positions:
                return False, "枪炮手落格无效。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.positions(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.positions(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0] or payload.get("x") is None:
            return -1000.0
        cell = Position(int(payload["x"]), int(payload["y"]))
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        nearest = min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=7)
        # Keep a distance preference past the normal engagement window.
        return 65.0 - 4.0 * min(7, nearest) + 1.0 / (1 + nearest)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = Position(int(payload["x"]), int(payload["y"]))
        if cell not in self.positions(battle, actor):
            raise ActionError("枪炮手落格无效。")
        gunner = SteelGunner(actor.player_id)
        battle.summon_unit(gunner, cell, summoner=actor)


class _SteelRegion(BattleFieldEffect):
    def __init__(self, name: str, description: str, source_id: str,
                 cells: list[Position], *, duration: int | None) -> None:
        super().__init__(name, description, duration=duration)
        self.source_id = source_id
        self.cells = frozenset(cells)

    def affected_cells(self, battle: Battle) -> list[Position]:
        return sorted(self.cells, key=lambda cell: (cell.y, cell.x))

    def contains(self, battle: Battle, unit: Unit) -> bool:
        return _present(unit) and any(cell in self.cells for cell in battle.unit_cells(unit))

    def board_marker(self, battle: Battle) -> str:
        return "壕" if isinstance(self, TrenchField) else "毒"


class TrenchField(_SteelRegion):
    """Dynamic movement restriction and a single public 1/3 steel guard."""

    def __init__(self, source_id: str, cells: list[Position], *, duration: int | None) -> None:
        super().__init__("壕沟", "非钢铁单位在本人轮进入或经过后当轮不能攻技，轮初已在这片壕沟的单位豁免；钢铁单位有1/3机会免伤并回1魔。",
                         source_id, cells, duration=duration)
        self._exempt_at_turn_start: set[str] = set()
        self._blocked_this_turn: set[str] = set()

    def on_turn_position_snapshot(self, battle: Battle, units: list[Unit]) -> None:
        self._exempt_at_turn_start = {unit.unit_id for unit in units
                                      if not _steel(unit) and self.contains(battle, unit)}
        self._blocked_this_turn.clear()

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        unit = ctx.unit
        if (_steel(unit) or unit.unit_id in self._exempt_at_turn_start
                or not battle.unit_belongs_to_current_turn(unit)):
            return
        if any(any(body in self.cells for body in battle.unit_cells_at(unit, step))
               for step in ctx.path):
            self._blocked_this_turn.add(unit.unit_id)

    def can_attack_target(self, battle: Battle, actor: Unit,
                          target: Unit) -> tuple[bool, str]:
        if actor.unit_id in self._blocked_this_turn:
            return False, "本轮经过壕沟，不能普攻。"
        return True, ""

    def blocks_skill_use(self, battle: Battle, actor: Unit,
                         skill: Skill) -> tuple[bool, str]:
        if actor.unit_id in self._blocked_this_turn:
            return True, "本轮经过壕沟，不能使用技能。"
        return False, ""

    def on_final_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (_steel(ctx.target) and self.contains(battle, ctx.target)
                and ctx.complete_block_chance < 1 / 3):
            ctx.complete_block_chance = 1 / 3
            ctx.complete_block_label = "壕沟钢铁防护"
            ctx.modifier_receipts.add(f"trench_guard:{self.source_id}")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ("complete_block" in ctx.modifier_receipts
                and f"trench_guard:{self.source_id}" in ctx.modifier_receipts
                and ctx.complete_block_label == "壕沟钢铁防护"):
            ctx.target.gain_mana(1)
            battle.log_public_event(f"{ctx.target.name} 在壕沟中挡住伤害，魔+1。",
                                    source=ctx.source, target=ctx.target)

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        super().on_any_turn_end(battle, ended_player_id)
        self._blocked_this_turn.clear()
        self._exempt_at_turn_start.clear()


def _resolve_gas_damage(battle: Battle, actor: Unit, queued: Any) -> None:
    target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
    if (not _present(target) or _steel(target)
            or not any(cell in queued.target_cells for cell in battle.unit_cells(target))):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=0,
        raw_damage=target.max_health / 4, is_skill=True,
        from_field_effect=True, action_name="化学毒气",
        tags={"skill", "chemical_gas"},
    ))


class ChemicalGasField(_SteelRegion):
    def __init__(self, source_id: str, cells: list[Position], *, duration: int | None) -> None:
        super().__init__("化学毒气", "非钢铁单位在区域中速−1；每个其本人进攻回合末血−1/4。",
                         source_id, cells, duration=duration)

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        return value - 1 if stat_name == "speed" and not _steel(unit) and self.contains(battle, unit) else value

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        super().on_any_turn_end(battle, ended_player_id)
        source = battle.units.get(self.source_id)
        if source is None or battle.current_turn_unit() is None:
            return
        for unit in battle.current_turn_bundle_units():
            if not _steel(unit) and self.contains(battle, unit):
                battle.queue_skill_effect_action(
                    actor=source, display_name="化学毒气", effect_code="chemical_gas",
                    payload={"target_unit_id": unit.unit_id, "target_must_occupy_declared_cell": True},
                    target_units=[unit], target_cells=self.affected_cells(battle), include_cell_units=False,
                    hostile=unit.player_id != source.player_id,
                    effect_resolver=_resolve_gas_damage,
                )


class SteelRegionSkill(WindowChargeSkill):
    """Common geometry only; each concrete region owns its settlement."""

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    region_size: tuple[int, int]
    region_type: type[_SteelRegion]
    source_limit: int

    def __init__(self, code: str, name: str, *, size: tuple[int, int],
                 region_type: type[_SteelRegion], source_limit: int,
                 window_uses: int) -> None:
        super().__init__(code, name, f"选择{size[0]}×{size[1]}可见区域，至少一格在范内，越界部分不结算。",
                         window_rounds=2, window_uses=window_uses,
                         target_mode="cell")
        self.region_size = size
        self.region_type = region_type
        self.source_limit = source_limit
        self.region_duration = None

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        width, height = self.region_size
        sizes = [(width, height), (height, width)] if width != height else [(width, height)]
        return list({tuple(cells): cells for w, h in sizes
                     for cells in remote_rectangle_patterns(battle, actor, w, h)}.values())

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有至少一格在范内的合法区域。"
        if payload and ("cells" in payload or "x" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择合法区域在棋盘内的全部格子。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview.update(target_unit_ids=[], secondary_cells=[], requires_target=True)
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        covered = battle.effect_units_at_cells(cells)
        score = -22.0
        for unit in covered:
            if self.region_type is ChemicalGasField:
                if _steel(unit):
                    continue
                benefit = 55.0 + min(unit.max_health / 4, unit.current_hp) * 18.0
            else:
                benefit = 45.0 if _steel(unit) else 32.0
            score += benefit if unit.player_id != actor.player_id and not _steel(unit) else (
                benefit if unit.player_id == actor.player_id and _steel(unit) else -benefit * 1.4)
        return score if score > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        existing = [effect for effect in battle.field_effects
                    if isinstance(effect, self.region_type) and effect.source_id == actor.unit_id]
        if len(existing) >= self.source_limit:
            battle.remove_field_effect(existing[0])
        battle.add_field_effect(self.region_type(actor.unit_id, cells, duration=self.region_duration), source=actor)


class TrenchSkill(SteelRegionSkill):
    def __init__(self) -> None:
        super().__init__("trench", "壕沟", size=(1, 5),
                         region_type=TrenchField, source_limit=2, window_uses=2)
        self.description = (
            "每2本人轮最多2次。选1×5壕沟，至少一格在范内，越界部分不结算。"
            "布置时没有即时受体。同源最多2片，再施放替换最早者。"
        )


class ChemicalGasSkill(SteelRegionSkill):
    def __init__(self) -> None:
        super().__init__("chemical_gas", "化学毒气", size=(5, 5),
                         region_type=ChemicalGasField, source_limit=1, window_uses=1)
        self.description = (
            "每2本人轮一次。选5×5毒气区，至少一格在范内，越界部分不结算。"
            "同源最多1片，再施放替换旧区。"
        )

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return [unit for unit in battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload))
                if not _steel(unit)]

