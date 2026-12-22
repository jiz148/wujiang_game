"""R185 Orca carrier and its three distinct summoned craft."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, MoveContext, Position, QueuedAction,
    Skill, Stats, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    PassiveEvasionSkill, StatModifierStatus, match_payload_pattern,
    pattern_selection_preview, payload_position, positions_to_dict,
)
from wujiang.tactical.heroes.kanzaki import SummonFollowerSkill
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.water_mage import WaterMageWaveSkill


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


def _placement_value(battle: Battle, actor: Unit, cell: Position, reach: int) -> float:
    distances = [battle.unit_distance_to_cell(enemy, cell) for enemy in battle.enemy_units(actor.player_id)
                 if _present(enemy)]
    if not distances:
        return 0.0
    nearest = min(distances)
    return 35.0 + max(0, reach + 2 - nearest) * 8.0 - max(0, nearest - reach - 2) * 2.0


def _shell_crossing_damage(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    for unit_id in queued.target_unit_ids:
        target = battle.units.get(unit_id)
        if (_present(target) and _present(actor)
                and not set(queued.target_cells).isdisjoint(battle.unit_cells(target))):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("defense"), is_skill=True,
                action_name="海螺炮弹穿人", tags={"skill", "orca_shell_crossing"},
            ))


class OrcaShellMovement(Trait):
    grants_pass_through = True

    def __init__(self) -> None:
        super().__init__("海螺炮弹直线冲刺", "直线普通移动可额外移动3格且能穿人；该回合不能普攻，每次穿人以当前守为攻造成伤害。")

    def bind(self, owner: Unit) -> "OrcaShellMovement":
        super().bind(owner)
        owner.ignore_units_while_moving = True
        return self

    @staticmethod
    def _straight(path: list[Position]) -> bool:
        if len(path) < 2:
            return False
        dx = path[1].x - path[0].x
        dy = path[1].y - path[0].y
        return all(b.x - a.x == dx and b.y - a.y == dy for a, b in zip(path, path[1:]))

    def modify_normal_move_distance(self, value: int) -> int:
        return value + 3

    def _base(self, actor: Unit) -> int:
        return max(0, int(actor.stat("speed")))

    def move_preview_constraints(self, actor: Unit) -> dict[str, int | bool]:
        return {"turn_budget": self._base(actor), "no_straight": bool(actor.attacks_used)}

    def normal_move_bonus_path(self, battle: Battle, actor: Unit,
                               destination: Position) -> list[Position] | None:
        if actor is not self.owner or actor.position is None or actor.attacks_used:
            return None
        dx, dy = destination.x - actor.position.x, destination.y - actor.position.y
        if not (dx == 0 or dy == 0 or abs(dx) == abs(dy)):
            return None
        try:
            return battle.find_path(actor, destination,
                                    max_distance=actor.remaining_normal_move_distance(battle),
                                    straight_only=True, use_movement_cost=True)
        except ActionError:
            return None

    def normal_move_destination_allowed(self, battle: Battle, actor: Unit,
                                        destination: Position) -> bool:
        if self.normal_move_bonus_path(battle, actor, destination) is not None:
            return True
        try:
            path = battle.find_path(actor, destination, max_distance=self._base(actor),
                                    use_movement_cost=True)
        except ActionError:
            return False
        return self.normal_move_path_allowed(battle, actor, path)

    def normal_move_path_allowed(self, battle: Battle, actor: Unit,
                                 path: list[Position]) -> bool:
        if len(path) < 2:
            return True
        cost = sum(battle.normal_movement_step_cost(actor, before, after)
                   for before, after in zip(path, path[1:]))
        if self._straight(path):
            return not actor.attacks_used and cost <= self._base(actor) + 3
        return cost <= self._base(actor)

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        if actor.has_status("海螺炮弹直线冲刺中"):
            return False, "海螺炮弹本回合直线移动后不能普攻。"
        return True, ""

    def ai_normal_move_candidate_score(self, battle: Battle, destination: Position,
                                       profile: Any, score: float, shared: Any) -> float:
        owner = self.owner
        if owner is None or owner.position is None:
            return score
        path = self.normal_move_bonus_path(battle, owner, destination)
        if path is None:
            path = battle.find_path(owner, destination, max_distance=owner.remaining_normal_move_distance(battle),
                                    use_movement_cost=True)
        if battle.path_crossing_events(owner, path):
            return score + shared.zero_path_effect_score(battle, owner, path)
        return score

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if owner is None or ctx.unit is not owner:
            return
        if self._straight(ctx.path) and not ctx.forced and not ctx.via_skill and not ctx.triggered_by_reaction:
            owner.add_status(StatModifierStatus("海螺炮弹直线冲刺中", speed_delta=3,
                                               duration=1, tick_scope="owner_turn_end"))
        crossings = battle.path_crossing_events(owner, ctx.path)
        for index, (target, cell) in enumerate(crossings):
            battle.queue_skill_effect_action(
                actor=owner, display_name="海螺炮弹穿人", effect_code="orca_shell_crossing",
                effect_resolver=_shell_crossing_damage, target_units=[target],
                target_cells=[cell], include_cell_units=False,
                hostile=target.player_id != owner.player_id,
                payload={"cells": [cell.to_dict()], "attack_power": owner.stat("defense")},
                segment_index=index, segment_count=len(crossings),
            )


class OrcaCraft(AbstractHero):
    role = "召唤物"
    attribute = "水"
    race = "鱼人"
    level = 1
    raw_skill_text = ""
    raw_trait_text = ""

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []


class OrcaShell(OrcaCraft):
    hero_code = "orca_shell"
    hero_name = "海螺炮弹"
    base_stats = Stats(attack=2, defense=5, speed=3, attack_range=1, mana=0)
    raw_trait_text = "直线移动的回合不能攻击，速+3，可穿人，穿人造成此单位守的伤害。"

    def build_traits(self) -> list[Trait]:
        return [OrcaShellMovement()]


class OrcaWaterFish(OrcaCraft):
    hero_code = "orca_water_fish"
    hero_name = "水炮鱼"
    base_stats = Stats(attack=3, defense=4, speed=4, attack_range=3, mana=0)


class OrcaMK2(OrcaCraft):
    hero_code = "orca_mk2"
    hero_name = "水陆两栖mk2"
    base_stats = Stats(attack=4, defense=4, speed=4, attack_range=4, mana=0)

    def upgrade(self, battle: Battle) -> None:
        if getattr(self, "orca_upgraded", False):
            return
        self.orca_upgraded = True
        self.name = "水陆两栖mk2+"
        self.add_status(StatModifierStatus("水陆两栖mk2+", speed_delta=1, range_delta=1,
                                           mana_delta=5))
        for skill in (WaterMageWaveSkill(), PassiveEvasionSkill(), OrcaFishMissileSkill()):
            self.skills.append(skill.bind(self))


class OrcaSummonSkill(SummonFollowerSkill):
    @property
    def public_summon_type(self):
        return self.craft_type

    ai_optional_choice_owned = True
    requires_choice_replay_when_used = True
    craft_type: type[OrcaCraft]

    def __init__(self, craft_type: type[OrcaCraft]) -> None:
        super().__init__()
        self.craft_type = craft_type
        self.code = craft_type.hero_code
        self.name = craft_type.hero_name
        self.description = f"每本人轮一次；外邻召唤{self.name}，身处大海时一次召唤两只。"

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        body = set(battle.unit_cells(actor))
        probe = self.craft_type(actor.player_id)
        return sorted((cell for cell in set(square_around_cells(battle, body, 1)) - body
                       if battle.can_place_unit(probe, cell)), key=lambda cell: (cell.y, cell.x))

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        except (ActionError, TypeError, ValueError):
            return -1000.0
        existing = sum(isinstance(unit, self.craft_type) and unit.summoner_id == actor.unit_id
                       and _present(unit) for unit in battle.player_units(actor.player_id))
        multiplier = 1.65 if battle.unit_in_weather("大海", actor) else 1.0
        return multiplier * _placement_value(battle, actor, cell,
                                             self.craft_type.base_stats.attack_range) - 19.0 * existing

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if prompt.get("kind") != "required_placement" or prompt.get("choice_context", {}).get("craft") != self.code:
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return None
        cell = Position(x, y)
        return (_placement_value(battle, actor, cell, self.craft_type.base_stats.attack_range)
                if cell in self.destinations(battle, actor) else None)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = payload_position(payload)
        if cell not in self.destinations(battle, actor):
            battle.log_public_event(f"{self.name}落格已失效。", source=actor)
            return
        doubled = battle.unit_in_weather("大海", actor)
        battle.summon_unit(self.craft_type(actor.player_id), cell, summoner=actor)
        if not doubled:
            return
        cells = self.destinations(battle, actor)
        if not cells:
            battle.log_public_event(f"{self.name}第二只没有合法落格。", source=actor)
            return
        options = [f"{pos.x},{pos.y}" for pos in cells]
        choice = battle.optional_position_choice(
            actor, options, action_name=f"{self.name}第二只落格", kind="required_placement",
            choice_context={"source_unit_id": actor.unit_id, "craft": self.code,
                            "option_labels": {key: f"在 {key} 召唤第二只{self.name}" for key in options}},
        )
        if choice in options:
            battle.summon_unit(self.craft_type(actor.player_id), cells[options.index(choice)], summoner=actor)


class OrcaShellSkill(OrcaSummonSkill):
    def __init__(self) -> None:
        super().__init__(OrcaShell)


class OrcaWaterFishSkill(OrcaSummonSkill):
    def __init__(self) -> None:
        super().__init__(OrcaWaterFish)


class OrcaMK2Skill(OrcaSummonSkill):
    def __init__(self) -> None:
        super().__init__(OrcaMK2)


class OrcaMK2UpgradeSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("orca_mk2_plus", "水陆两栖mk2+",
                         "每两本人轮一次，选择范内原生MK2永久升级为攻4守4速5范5魔5，并获得水波炮、回避、鱼类导弹。",
                         cooldown_turns=2, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[OrcaMK2]:
        return [unit for unit in battle.all_units()
                if isinstance(unit, OrcaMK2)
                and not getattr(unit, "orca_upgraded", False) and _present(unit)
                and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "范内没有可选中且未升级的水陆两栖mk2。"
        if payload and payload.get("target_unit_id") and payload["target_unit_id"] not in {u.unit_id for u in targets}:
            return False, "升级目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target_id = payload.get("resolved_target_unit_id") or payload.get("target_unit_id")
        return [unit for unit in self.targets(battle, actor)
                if unit.unit_id == target_id]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        target = targets[0]
        if target.player_id != actor.player_id:
            return -100.0
        nearest = min((battle.distance_between_units(target, enemy)
                       for enemy in battle.enemy_units(actor.player_id) if _present(enemy)), default=9)
        return 48.0 + max(0, 6 - nearest) * 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            raise ActionError("升级目标已离开范围。")
        target = targets[0]
        checked = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                         is_hostile=target.player_id != actor.player_id, tags={"skill", self.code})
        if not checked.cancelled and isinstance(checked.target, OrcaMK2):
            checked.target.upgrade(battle)
            battle.log_public_event(f"{actor.name} 将 {checked.target.name} 升级。", source=actor, target=checked.target)


def _fish_missile_targets(battle: Battle, actor: Unit, cells: list[Position], sea_tracking: bool) -> list[Unit]:
    targets = {unit.unit_id: unit for unit in battle.effect_units_at_cells(cells, ignore=actor)}
    if sea_tracking:
        missile = actor.skill_map().get("orca_fish_missile")
        for unit_id in sorted(getattr(missile, "_evaded_during_volley", ())):
            target = battle.units.get(unit_id)
            if _present(target):
                targets.setdefault(unit_id, target)
    return list(targets.values())


def _queue_fish_missile(battle: Battle, actor: Unit, cells: list[Position], sea_tracking: bool, index: int) -> None:
    battle.queue_skill_effect_action(
        actor=actor, display_name=f"鱼类导弹第{index + 1}发",
        effect_code="orca_fish_missile", effect_resolver=_fish_missile_hit,
        target_units=_fish_missile_targets(battle, actor, cells, sea_tracking),
        target_cells=cells, include_cell_units=False,
        payload={"cells": positions_to_dict(cells), "sea_tracking": sea_tracking},
        segment_index=index, segment_count=2,
    )


def _fish_missile_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    cells = queued.target_cells
    sea_tracking = bool(queued.payload.get("sea_tracking"))
    for target in _fish_missile_targets(battle, actor, cells, sea_tracking):
        if not _present(actor) or not _present(target):
            continue
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"),
            is_skill=True, action_name="鱼类导弹", tags={"skill", "orca_fish_missile"},
        ))
    if queued.payload["segment_index"] == 0 and _present(actor):
        _queue_fish_missile(battle, actor, cells, sea_tracking, 1)


class OrcaFishMissileSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("orca_fish_missile", "鱼类导弹",
                         "本战一次；范内选3×3区域，连续两次技能伤；大海中追踪原受体的回避。",
                         max_uses_per_battle=1, target_mode="cell")
        self._volley_target_ids: set[str] = set()
        self._evaded_during_volley: set[str] = set()

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        if "evasion" not in ctx.tags or ctx.unit.unit_id not in self._volley_target_ids:
            return
        pending = battle.pending_chain
        queued = (pending.queued_action if pending is not None
                  else getattr(battle, "_reaction_trait_suppression_action", None))
        if (queued is not None and queued.actor_id == self.owner.unit_id
                and queued.payload.get("effect_code") == "orca_fish_missile"):
            self._evaded_during_volley.add(ctx.unit.unit_id)

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return remote_rectangle_patterns(battle, actor, 3, 3)

    def chosen_cells(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and "cells" in payload:
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, TypeError, ValueError) as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview.update({"target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(
            [Position(cell["x"], cell["y"]) for cell in preview["cells"]], ignore=actor)],
            "secondary_cells": [], "requires_target": True})
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            targets = self.get_target_units_for_payload(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        score = -30.0
        for target in targets:
            if target.magic_immunity:
                continue
            unshielded_hits = max(0, 2 - target.total_shields())
            damage = min(target.current_hp, unshielded_hits * battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            value = damage * 100.0
            if damage >= target.current_hp:
                value += 95.0
            score += value if target.player_id != actor.player_id else -1.3 * value
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen_cells(battle, actor, payload)
        targets = self.get_target_units_for_payload(battle, actor, payload)
        sea_tracking = battle.unit_in_weather("大海", actor)
        self._volley_target_ids = {unit.unit_id for unit in targets} if sea_tracking else set()
        self._evaded_during_volley.clear()
        _queue_fish_missile(battle, actor, cells, sea_tracking, 0)
