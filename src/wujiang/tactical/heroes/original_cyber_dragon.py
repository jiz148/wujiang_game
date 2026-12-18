"""R228 original Cyber Dragon's owner-turn stat and body reconfiguration."""

from __future__ import annotations

from copy import copy
from typing import Any

from wujiang.tactical.engine.core import Battle, Position, Stats, Trait, Unit
from wujiang.tactical.heroes.mechanics.stat_allocation import StatAllocation


TOTAL = 12
_ALLOCATION = StatAllocation.all_stats(TOTAL)
STATS = _ALLOCATION.order
LABELS = ("攻", "守", "速", "范", "魔")
ADJACENT = ((1, 0), (-1, 0), (0, 1), (0, -1))


def allocations() -> list[tuple[int, int, int, int, int]]:
    return [(a, d, s, r, TOTAL - a - d - s - r)
            for a in range(1, 10) for d in range(1, 10)
            for s in range(1, 10) for r in range(1, 10)
            if a + d + s + r <= TOTAL]


ALLOCATIONS = tuple(allocations())


class OriginalCyberDragonRebalance(Trait):
    """Commit one conserved allocation and connected 1–6-cell body per owner turn."""

    requires_initial_turn_choice = True
    requires_damage_choice = True
    ai_optional_choice_owned = True

    def __init__(self) -> None:
        super().__init__("原始电子龙重配",
                         "仅本人轮初可重配攻守速范魔共12点及1至6格正交连通身体。")
        self.initial_placement_done = False

    @staticmethod
    def body_endpoints(battle: Battle, owner: Unit) -> list[Position]:
        cells = set(battle.unit_cells(owner))
        endpoints = [cell for cell in cells
                     if sum(cell.offset(dx, dy) in cells for dx, dy in ADJACENT) <= 1]
        return sorted(endpoints or cells, key=lambda cell: (cell.y, cell.x))

    @staticmethod
    def _body_probe(owner: Unit, anchor: Position, cells: list[Position]) -> Unit:
        probe = copy(owner)
        probe.position = anchor
        probe.set_footprint_offsets((cell.x - anchor.x, cell.y - anchor.y) for cell in cells)
        return probe

    def body_is_legal(self, battle: Battle, owner: Unit, anchor: Position,
                      cells: list[Position], *, observer_view: bool) -> bool:
        probe = self._body_probe(owner, anchor, cells)
        if not battle.can_place_unit(probe, anchor, ignore=owner, mover=probe,
                                     ignore_units=observer_view):
            return False
        if observer_view:
            for cell in cells:
                for occupant in battle.units_at(cell, ignore=owner):
                    visible = (occupant.player_id == owner.player_id
                               or battle.unit_can_be_selected(occupant, actor=owner)[0])
                    if visible and battle.blocks_position_for(occupant, mover=probe):
                        return False
        return True

    def next_cells(self, battle: Battle, owner: Unit, anchor: Position,
                   selected: list[Position], *, observer_view: bool = True) -> list[Position]:
        if len(selected) >= 6:
            return []
        current = set(selected)
        frontier = {cell.offset(dx, dy) for cell in selected for dx, dy in ADJACENT} - current
        return sorted((cell for cell in frontier
                       if self.body_is_legal(battle, owner, anchor, [*selected, cell],
                                             observer_view=observer_view)),
                      key=lambda cell: (cell.y, cell.x))

    @staticmethod
    def visible_enemies(battle: Battle, owner: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(owner.player_id)
                if unit.alive and not unit.banished and unit.position is not None
                and battle.unit_can_be_selected(unit, actor=owner)[0]]

    def allocation_score(self, battle: Battle, owner: Unit,
                         values: tuple[int, int, int, int, int]) -> float:
        attack, defense, speed, attack_range, mana = values
        enemies = self.visible_enemies(battle, owner)
        nearest = min((battle.distance_between_units(owner, enemy) for enemy in enemies), default=6)
        threatened = any(battle.distance_between_units(owner, enemy)
                         <= enemy.stat("speed") + enemy.targeting_range() for enemy in enemies)
        reach = speed + attack_range
        mana_demand = any(skill.mana_cost > 0 for skill in owner.skills)
        return (attack * (10 if reach >= nearest else 4)
                + defense * (9 if threatened else 5)
                + min(speed, nearest) * 5 + min(attack_range, nearest) * 5
                + mana * (6 if mana_demand else 0)
                + (28 if reach >= nearest else -6 * min(5, nearest - reach)))

    def shape_score(self, battle: Battle, owner: Unit, cells: list[Position]) -> float:
        enemies = self.visible_enemies(battle, owner)
        if not enemies:
            return -8 * (len(cells) - 1)
        nearest = min(battle.unit_distance_to_cell(enemy, cell)
                      for enemy in enemies for cell in cells)
        return -12 * nearest - 8 * (len(cells) - 1)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        context = prompt.get("choice_context") or {}
        if actor is not self.owner or context.get("original_cyber_rebalance") != actor.unit_id:
            return None
        stage = context.get("stage")
        if stage == "start":
            current = tuple(int(getattr(actor.base_stats, name)) for name in STATS)
            best = max(self.allocation_score(battle, actor, values) for values in ALLOCATIONS)
            gain = best - self.allocation_score(battle, actor, current)
            return (gain - 9 if choice == "configure" else 0.0) if choice in {"keep", "configure"} else -1000.0
        if stage == "stat":
            try:
                prefix = tuple(int(value) for value in context.get("selected", ())) + (int(choice),)
            except (TypeError, ValueError):
                return -1000.0
            return max((self.allocation_score(battle, actor, values)
                        for values in ALLOCATIONS if values[:len(prefix)] == prefix),
                       default=-1000.0)
        if stage == "anchor":
            try:
                x, y = (int(part) for part in choice.split(",", 1))
            except (TypeError, ValueError):
                return -1000.0
            cell = Position(x, y)
            return (self.shape_score(battle, actor, [cell])
                    if cell in self.body_endpoints(battle, actor) else -1000.0)
        if stage == "shape":
            try:
                selected = [Position(int(item["x"]), int(item["y"]))
                            for item in context.get("selected_cells", [])]
                anchor = selected[0]
                cells = selected if choice == "finish" else [
                    *selected, Position(*(int(part) for part in choice.split(",", 1)))]
            except (IndexError, KeyError, TypeError, ValueError):
                return -1000.0
            if choice != "finish" and cells[-1] not in self.next_cells(battle, actor, anchor, selected):
                return -1000.0
            return self.shape_score(battle, actor, cells)
        return None

    def _choose_stats(self, battle: Battle, owner: Unit) -> tuple[int, int, int, int, int] | None:
        selected: list[int] = []
        remaining = TOTAL
        for index, label in enumerate(LABELS[:4]):
            minimum_after = 3 - index
            options = [str(value) for value in range(1, remaining - minimum_after + 1)]
            choice = battle.optional_position_choice(
                owner, options, action_name=f"原始电子龙：分配{label}（余{remaining}点）",
                kind="required_option_selection",
                choice_context={"original_cyber_rebalance": owner.unit_id,
                                "stage": "stat", "selected": list(selected),
                                "allocation": _ALLOCATION.from_base(owner.base_stats, selected),
                                "option_labels": {option: f"{label} {option}；余{remaining-int(option)}点"
                                                  for option in options}},
            )
            if choice not in options:
                return None
            value = int(choice)
            selected.append(value)
            remaining -= value
        result = (*selected, remaining)
        return result if result in ALLOCATIONS else None

    def _choose_body(self, battle: Battle, owner: Unit) -> tuple[Position, list[Position]] | None:
        anchors = self.body_endpoints(battle, owner)
        options = [f"{cell.x},{cell.y}" for cell in anchors]
        choice = battle.optional_position_choice(
            owner, options, action_name="原始电子龙：选择现有身体端格作为锚",
            kind="required_placement",
            choice_context={"original_cyber_rebalance": owner.unit_id, "stage": "anchor",
                            "option_labels": {option: f"以（{cell.x+1},{cell.y+1}）为身体端格"
                                              for option, cell in zip(options, anchors)}},
        )
        if choice not in options:
            return None
        anchor = anchors[options.index(choice)]
        selected = [anchor]
        while len(selected) < 6:
            candidates = self.next_cells(battle, owner, anchor, selected)
            if not candidates:
                break
            options = ["finish", *(f"{cell.x},{cell.y}" for cell in candidates)]
            choice = battle.optional_position_choice(
                owner, options, action_name="原始电子龙：逐格扩展身体或完成",
                kind="required_option_selection",
                choice_context={"original_cyber_rebalance": owner.unit_id,
                                "stage": "shape", "board_cells": True,
                                "selected_cells": [cell.to_dict() for cell in selected],
                                "preview_cells_by_option": {
                                    "finish": [cell.to_dict() for cell in selected],
                                    **{f"{cell.x},{cell.y}": [part.to_dict() for part in [*selected, cell]]
                                       for cell in candidates}},
                                "option_labels": {"finish": "完成身体", **{
                                    f"{cell.x},{cell.y}": f"加入（{cell.x+1},{cell.y+1}）"
                                    for cell in candidates}}},
            )
            if choice == "finish":
                break
            if choice not in options:
                return None
            selected.append(candidates[options.index(choice) - 1])
        return anchor, selected

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if (owner is None or not owner.alive or owner.banished or owner.position is None
                or battle.current_turn_slot_unit_id() != owner.unit_id):
            return
        options = ["keep", "configure"] if self.initial_placement_done else ["configure"]
        choice = battle.optional_position_choice(
            owner, options, action_name="原始电子龙：轮初重配",
            kind="required_option_selection",
            choice_context={"original_cyber_rebalance": owner.unit_id, "stage": "start",
                            "option_labels": {"keep": "保持当前配置", "configure": "重配能力与身体"}},
        )
        if choice != "configure":
            return
        allocation = self._choose_stats(battle, owner)
        body = self._choose_body(battle, owner) if allocation is not None else None
        if body is None or allocation is None:
            return
        anchor, cells = body
        if not self.body_is_legal(battle, owner, anchor, cells, observer_view=False):
            battle.log_public_event(f"{owner.name} 的身体重配没有合法空间，保持原配置。", source=owner)
            return
        owner.base_stats = Stats(*allocation)
        owner.clamp_mana()
        owner.position = anchor
        owner.set_footprint_cells(cells)
        self.initial_placement_done = True
        battle.sync_linked_units()
        battle.log_public_event(
            f"{owner.name} 重配：攻{allocation[0]}守{allocation[1]}速{allocation[2]}范{allocation[3]}魔{allocation[4]}，身体{len(cells)}格。",
            source=owner, target=owner)
