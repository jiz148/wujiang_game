"""R279 confirmed paired raiders and point-funded elite summon."""

from __future__ import annotations

from itertools import combinations
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, MoveContext, Position, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.mana_point_cost import ManaPointCostSkill
from wujiang.tactical.heroes.mechanics.goblin_beg import GoblinBegSkill
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells


class GoblinRaiderLife(Trait):
    def __init__(self) -> None:
        super().__init__("突袭后自毁", "完成一次普通攻击后自毁，并使同源哥布林皇帝魔力点+1。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[Any],
                                 missed: bool) -> None:
        owner = self.owner
        if owner is None or owner is not actor or not owner.alive or owner.unit_id not in battle.units:
            return
        emperor = battle.units.get(owner.summoner_id or "")
        owner.current_hp = 0
        owner.alive = False
        battle.remove_unit(owner)
        battle.log_public_event(f"{owner.name} 攻击后自行破坏。", source=owner)
        if emperor is not None and emperor.alive and emperor.hero_code == "excel_r279":
            gained = emperor.gain_mana_points(1)
            battle.log_public_event(f"{emperor.name} 因突袭部队自毁获得 {gained:g} 魔力点。",
                                    source=emperor)


class GoblinRaider(AbstractHero):
    hero_code = "goblin_emperor_raider"
    hero_name = "哥布林突袭部队"
    role = "召唤物"
    attribute = "土"
    race = "兽人"
    level = 1
    base_stats = Stats(attack=4, defense=2, speed=5, attack_range=1, mana=0)
    raw_skill_text = ""
    raw_trait_text = "完成普通攻击后自毁，同源哥布林皇帝魔力点+1。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [GoblinRaiderLife()]


class GoblinElite(AbstractHero):
    hero_code = "goblin_emperor_elite"
    hero_name = "哥布林精英部队"
    role = "召唤物"
    attribute = "土"
    race = "兽人"
    level = 1
    base_stats = Stats(attack=4, defense=5, speed=4, attack_range=1, mana=0)
    raw_skill_text = ""
    raw_trait_text = "无"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []


class _GoblinSummonSkill(ManaPointCostSkill):
    @property
    def public_summon_type(self):
        return self.summon_type

    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True
    summon_type: type[AbstractHero]
    count: int

    def __init__(self, code: str, name: str, description: str, *,
                 points: float, count: int, once: bool,
                 summon_type: type[AbstractHero]) -> None:
        super().__init__(code, name, description, mana_point_cost=points,
                         max_uses_per_turn=1 if once else None, target_mode="cell")
        self.count = count
        self.summon_type = summon_type

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None or actor.banished:
            return []
        body = set(battle.unit_cells(actor))
        probe = self.summon_type(actor.player_id)
        return sorted({cell for origin in body for cell in battle.neighbors(origin)
                       if cell not in body and battle.can_place_unit(probe, cell)},
                      key=lambda cell: (cell.y, cell.x))

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        cells = self.destinations(battle, actor)
        return [list(pair) for pair in combinations(cells, self.count)]

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_goblin_summon_cells")
        if declared:
            return declared
        if self.count == 1:
            cell = payload_position(payload)
            if cell not in self.destinations(battle, actor):
                raise ActionError("哥布林部队落格不合法。")
            return [cell]
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if len(self.destinations(battle, actor)) < self.count:
            return False, f"周围不足 {self.count} 块合法部队落格。"
        if payload and ("cells" in payload or "x" in payload or "y" in payload):
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        if self.count == 1:
            return {"cells": positions_to_dict(self.destinations(battle, actor)),
                    "target_unit_ids": [], "secondary_cells": [], "requires_target": True}
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_goblin_summon_cells": positions_to_dict(
            self.chosen_cells(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if self.count == 1:
            return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                     "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(pair)} for pair in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if unit.alive and not unit.banished and unit.position is not None]
        distances = [min((battle.unit_distance_to_cell(enemy, cell) for enemy in enemies),
                         default=8) for cell in cells]
        strategic = sum(max(0.0, 6.0 - distance) * 8.0 for distance in distances)
        score = (45.0 if self.count == 2 else 38.0) + strategic
        return score - self.uses_this_turn * (30.0 if self.count == 1 else 0.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for cell in self.chosen_cells(battle, actor, payload):
            child = self.summon_type(actor.player_id)
            if battle.can_place_unit(child, cell):
                battle.summon_unit(child, cell, summoner=actor)
                battle.log_public_event(f"{actor.name} 召唤 {child.name}。", source=actor,
                                        target=child)


class GoblinRaidSkill(_GoblinSummonSkill):
    def __init__(self) -> None:
        super().__init__("goblin_emperor_raid", "哥布林突袭部队",
                         "每本人回合一次，在两块本人外邻合法格各召一只哥布林突袭部队。",
                         points=0, count=2, once=True, summon_type=GoblinRaider)


class GoblinEliteSkill(_GoblinSummonSkill):
    ai_nonhostile_throttle_exempt = True

    def __init__(self) -> None:
        super().__init__("goblin_emperor_elite", "哥布林精英部队",
                         "支付2魔力点，在本人外邻合法格召一只哥布林精英部队。",
                         points=2, count=1, once=False, summon_type=GoblinElite)


class GoblinCustodyLock(StatusEffect):
    def __init__(self, source_unit_id: str, skill_code: str) -> None:
        super().__init__("哥布林收押封技", "三轮内不能再使用刚刚使用的主动技能。",
                         duration=3, tick_scope="owner_turn_end")
        self.source_unit_id = source_unit_id
        self.skill_code = skill_code

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return ((True, "收押期间不能再次使用这个技能。")
                if actor is self.owner and skill.code == self.skill_code else (False, ""))


class GoblinCustodyWatcher(StatusEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("哥布林收押监视", "被哥布林收押光环覆盖时，用过的主动技能封锁三轮。")
        self.source_unit_id = source_unit_id
        self.pending_skills: list[tuple[str, int, bool]] = []

    def on_any_skill_declared(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if actor is not self.owner or skill.timing != "active":
            return
        source = battle.units.get(self.source_unit_id)
        covered = (source is not None and source.alive and source.has_status("收押")
                   and _custody_covers(battle, source, actor))
        self.pending_skills.append((skill.code, battle.turn_number, covered))

    def on_own_skill_finished(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        source = battle.units.get(self.source_unit_id)
        index = next((index for index in range(len(self.pending_skills) - 1, -1, -1)
                      if self.pending_skills[index][0] == skill.code), None)
        declared = self.pending_skills.pop(index) if index is not None else None
        covered_at_declaration = (declared is not None and declared[1] == battle.turn_number
                                  and declared[2])
        if (actor is not self.owner or source is None or not source.alive
                or actor.player_id == source.player_id or skill.timing != "active"
                or not source.has_status("收押")
                or not covered_at_declaration):
            return
        for old in list(actor.statuses):
            if (isinstance(old, GoblinCustodyLock) and old.source_unit_id == source.unit_id
                    and old.skill_code == skill.code):
                actor.remove_status(old, battle)
        actor.add_status(GoblinCustodyLock(source.unit_id, skill.code), source=source)
        battle.log_public_event(f"{actor.name} 被收押，三轮内不能再使用【{skill.name}】。",
                                source=source, target=actor)


def _custody_cells(battle: Battle, source: Unit) -> list[Position]:
    centers = [unit for unit in battle.all_units()
               if unit.player_id == source.player_id and unit.alive and not unit.banished
               and unit.position is not None and "哥布林" in unit.name]
    cells = {cell for unit in centers
             for cell in square_around_cells(battle, battle.unit_cells(unit), 2)}
    return sorted(cells, key=lambda cell: (cell.y, cell.x))


def _custody_covers(battle: Battle, source: Unit, target: Unit) -> bool:
    return (target.alive and not target.banished and target.position is not None
            and bool(set(_custody_cells(battle, source)).intersection(battle.unit_cells(target))))


class GoblinCustodyAura(BattleFieldEffect):
    def __init__(self, source_unit_id: str) -> None:
        super().__init__("哥布林收押光环", "己方哥布林周围5×5的敌人使用主动技能后封锁该技能。")
        self.source_unit_id = source_unit_id

    def on_unit_entered(self, battle: Battle, unit: Unit) -> None:
        source = battle.units.get(self.source_unit_id)
        if source is None or unit.player_id == source.player_id:
            return
        if not any(isinstance(status, GoblinCustodyWatcher)
                   and status.source_unit_id == source.unit_id for status in unit.statuses):
            unit.add_status(GoblinCustodyWatcher(source.unit_id), source=source)

    def attach_existing_enemies(self, battle: Battle) -> None:
        for unit in list(battle.all_units()):
            self.on_unit_entered(battle, unit)

    def remove_watchers(self, battle: Battle) -> None:
        for unit in list(battle.all_units()):
            for status in list(unit.statuses):
                if (isinstance(status, GoblinCustodyWatcher)
                        and status.source_unit_id == self.source_unit_id):
                    unit.remove_status(status, battle)


class GoblinCustodyActive(StatusEffect):
    def __init__(self) -> None:
        super().__init__("收押", "开启时己方所有哥布林的5×5光环封锁敌方用过的主动技能。")


class GoblinCustodySkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("goblin_emperor_custody", "收押",
                         "开关技能：每本人回合开始至多切换一次；己方哥布林周围5×5敌人使用主动技能后，三轮不能再用同一技能。",
                         max_uses_per_turn=1, target_mode="self")
        self.field: GoblinCustodyAura | None = None

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.moved_this_turn or actor.attacks_used:
            return False, "收押只能在本人回合开始时切换。"
        if not actor.has_status("收押") and actor.has_status("通行税"):
            return False, "通行税和收押不能同时开启。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = _custody_cells(battle, actor)
        targets = [unit.unit_id for unit in battle.effect_units_at_cells(cells)
                   if unit.player_id != actor.player_id]
        return {"cells": positions_to_dict(cells), "target_unit_ids": targets,
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.has_status("收押"):
            return -1000.0
        threatened = [unit for unit in battle.enemy_units(actor.player_id)
                      if _custody_covers(battle, actor, unit)
                      and any(skill.timing == "active" for skill in unit.skills)]
        return 22.0 * len(threatened) if threatened else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        current = actor.get_status("收押")
        if current is not None:
            actor.remove_status(current, battle)
            self._remove_field(battle)
            battle.log_public_event(f"{actor.name} 关闭收押。", source=actor)
            return
        actor.add_status(GoblinCustodyActive(), source=actor)
        self.field = GoblinCustodyAura(actor.unit_id)
        battle.add_field_effect(self.field, source=actor)
        self.field.attach_existing_enemies(battle)
        battle.log_public_event(f"{actor.name} 开启收押。", source=actor)

    def _remove_field(self, battle: Battle) -> None:
        if self.field is not None:
            self.field.remove_watchers(battle)
            if self.field in battle.field_effects:
                battle.remove_field_effect(self.field)
            self.field = None

    def on_owner_removed(self, battle: Battle) -> None:
        self._remove_field(battle)


class GoblinTaxActive(StatusEffect):
    def __init__(self) -> None:
        super().__init__("通行税", "己方名含哥布林单位周围5×5内起步的敌人，每次位移动作现血减半。")


class GoblinTaxAura(BattleFieldEffect):
    """One tax per completed movement, using its original occupied cells."""

    def __init__(self, source_unit_id: str) -> None:
        super().__init__("哥布林通行税光环", "敌人从任一己方哥布林5×5区域起步移动时现血减半。")
        self.source_unit_id = source_unit_id

    def affected_cells(self, battle: Battle) -> list[Position]:
        source = battle.units.get(self.source_unit_id)
        return _custody_cells(battle, source) if source is not None else []

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        source = battle.units.get(self.source_unit_id)
        target = ctx.unit
        if (source is None or not source.alive or not source.has_status("通行税")
                or target.player_id == source.player_id or not target.alive
                or ctx.cancelled or ctx.start == ctx.end):
            return
        origin_cells = battle.unit_cells_at(target, ctx.start)
        if not set(origin_cells).intersection(_custody_cells(battle, source)):
            return
        before = target.current_hp
        target.current_hp = round(before * 0.5, 4)
        battle.log_public_event(f"{target.name} 从哥布林光环内移动，缴通行税：血 {before:g}→{target.current_hp:g}。",
                                source=source, target=target)


class GoblinTaxSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("goblin_emperor_tax", "通行税",
                         "开关技能；每本人回合开始最多切换一次。敌人从己方哥布林周围5×5起步移动时现血减半，每次位移只结算一次。",
                         max_uses_per_turn=1, target_mode="self")
        self.field: GoblinTaxAura | None = None

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.moved_this_turn or actor.attacks_used:
            return False, "通行税只能在本人回合开始时切换。"
        if not actor.has_status("通行税") and actor.has_status("收押"):
            return False, "通行税和收押不能同时开启。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = _custody_cells(battle, actor)
        targets = [unit.unit_id for unit in battle.effect_units_at_cells(cells)
                   if unit.player_id != actor.player_id]
        return {"cells": positions_to_dict(cells), "target_unit_ids": targets,
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.has_status("通行税"):
            return -1000.0
        covered = [unit for unit in battle.enemy_units(actor.player_id)
                   if _custody_covers(battle, actor, unit) and not unit.cannot_move]
        return sum(15.0 + unit.current_hp * 11.0 for unit in covered) if covered else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        current = actor.get_status("通行税")
        if current is not None:
            actor.remove_status(current, battle)
            self._remove_field(battle)
            battle.log_public_event(f"{actor.name} 关闭通行税。", source=actor)
            return
        actor.add_status(GoblinTaxActive(), source=actor)
        self.field = GoblinTaxAura(actor.unit_id)
        battle.add_field_effect(self.field, source=actor)
        battle.log_public_event(f"{actor.name} 开启通行税。", source=actor)

    def _remove_field(self, battle: Battle) -> None:
        if self.field is not None:
            if self.field in battle.field_effects:
                battle.remove_field_effect(self.field)
            self.field = None

    def on_owner_removed(self, battle: Battle) -> None:
        self._remove_field(battle)


class GoblinEmperorBegSkill(GoblinBegSkill):
    def __init__(self) -> None:
        super().__init__("goblin_emperor_beg", protection_turn_ends=1,
                         all_enemy_damage=False)
