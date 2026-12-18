"""R200 Proud Knight: two distinct mounts, public coin summons and conquest."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from wujiang.platform.id_sequence import isolated_ids
from wujiang.tactical.engine.core import ActionError, Battle, Position, Skill, Stats, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import StatModifierStatus, positions_to_dict
from wujiang.tactical.heroes.mechanics.piercing_control import piercing_nondamage_recipient
from wujiang.tactical.heroes.mechanics.status_replacement import replace_status_by_name


_STEEL_HORSE_RECALL = "钢铁马召回冷却"
_warhorse_scoring = ContextVar("proud_knight_warhorse_candidate_scoring", default=None)


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class ProudRideableTrait(Trait):
    def __init__(self, *, allow_any_ally: bool = False) -> None:
        super().__init__("可乘骑", "己方一格单位可通过合法重合移动乘上此坐骑。")
        self.allow_any_ally = allow_any_ally

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return bool(self.allow_any_ally and mount is self.owner and mount.is_mount
                    and mount.player_id == rider.player_id and rider is not mount
                    and not rider.is_mount
                    and len(battle.unit_cells(rider)) == 1
                    and battle.rider_for(mount) in (None, rider))


class SteelHorse(AbstractHero):
    hero_code = "proud_knight_steel_horse"
    hero_name = "钢铁马"
    role = "坐骑"
    attribute = "钢"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=0, defense=5, speed=4, attack_range=0, mana=0)
    stat_minimums = {"attack": 0, "attack_range": 0}
    targeting_range_minimum = 0
    footprint_width = 1
    footprint_height = 2

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [ProudRideableTrait()]


class HolyWarhorse(AbstractHero):
    hero_code = "proud_knight_holy_warhorse"
    hero_name = "神圣战骑"
    role = "坐骑"
    attribute = "光"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=4, defense=4, speed=5, attack_range=1, mana=0)

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.is_mount = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [ProudRideableTrait(allow_any_ally=True)]


class ProudKnightAIPolicy(HeroAIPolicy):
    def mounted_move_destinations(self, battle: Battle, actor: Unit) -> set[Position]:
        return {horse.position for horse in battle.player_units(actor.player_id)
                if isinstance(horse, HolyWarhorse) and _present(horse)
                and horse.ridden_by_unit_id is None}

    def normal_move_candidate_score(self, battle: Battle, actor: Unit,
                                    destination: Position, profile: Any,
                                    score: float, shared: Any) -> float:
        # The ordinary move score already values attacks enabled by the new cell.
        horse = next((unit for unit in battle.units_at(destination)
                      if isinstance(unit, HolyWarhorse) and unit.player_id == actor.player_id), None)
        if horse is None:
            return score
        current = battle.mounted_unit_for(actor)
        if current is None:
            return score + 60.0
        return score + 8.0 * (horse.current_hp - current.current_hp
                               + horse.stat("defense") - current.stat("defense"))

    def lightweight_normal_move_payload(self, battle: Battle, actor: Unit,
                                        cells: list[Position], *, retreating: bool = False) -> dict | None:
        available = self.mounted_move_destinations(battle, actor)
        options = [cell for cell in cells if cell in available]
        if not options:
            return None
        targets = [cell for enemy in battle.enemy_units(actor.player_id)
                   if _present(enemy) and not enemy.is_stealthed() for cell in battle.unit_cells(enemy)]

        def distance(cell: Position) -> int:
            return min((cell.distance_to(target) for target in targets), default=0)

        chosen = (max if retreating else min)(options, key=distance)
        if actor.position is not None and battle.mounted_unit_for(actor) is not None:
            progress = distance(chosen) - distance(actor.position)
            if (progress if retreating else -progress) <= 0:
                return None
        return {"type": "move", "unit_id": actor.unit_id, **chosen.to_dict()}


def _owned_steel_horse(battle: Battle, actor: Unit) -> Unit | None:
    return next((unit for unit in battle.all_units() if _present(unit)
                 and unit.hero_code == SteelHorse.hero_code
                 and unit.summoner_id == actor.unit_id), None)


class SteelHorseStart(Trait):
    def __init__(self) -> None:
        super().__init__("钢铁马开局", "按骑士通则开局乘骑守5速4的钢铁马。")

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if not _present(owner) or _owned_steel_horse(battle, owner) is not None:
            return
        horse = SteelHorse(owner.player_id)
        horse.summoner_id = owner.unit_id
        horse.mount_owner_id = owner.unit_id
        horse.is_mount = True
        horse.can_act_on_entry_turn = True
        horse.turn_ready = True
        battle.add_unit(horse, owner.position)
        battle.set_mounted_state(owner, horse)

    def on_owned_summon_destroyed(self, battle: Battle, summon: Unit) -> None:
        owner = self.owner
        if owner is None or not isinstance(summon, SteelHorse) or summon.mount_owner_id != owner.unit_id:
            return
        own_turn_still_open = (battle.unit_belongs_to_current_turn(owner)
                               and getattr(battle, "_resolving_turn_end_player_id", None) is None)
        duration = 2 if own_turn_still_open else 1
        replace_status_by_name(battle, owner, StatusEffect(
            _STEEL_HORSE_RECALL, "隔一个完整本人轮后才可重新召回。", duration=duration,
            tick_scope="owner_turn_end"))


class SteelHorseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("proud_steel_horse", "钢铁马", "召回并乘骑守5速4的钢铁马。", target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if _owned_steel_horse(battle, actor) is not None:
            return False, "钢铁马仍在场。"
        if actor.has_status(_STEEL_HORSE_RECALL):
            return False, "钢铁马被破坏后需隔一个完整本人轮才能召回。"
        if actor.position is None:
            return False, "骑士不在场。"
        with isolated_ids():
            horse = SteelHorse(actor.player_id)
            horse.is_mount = True
            horse.mount_owner_id = actor.unit_id
            return (True, "") if battle.can_place_unit(horse, actor.position) else (False, "当前位置不能召回钢铁马。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        return 70.0 if self.can_use(battle, actor, payload)[0] else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("骑士不在场。")
        horse = SteelHorse(actor.player_id)
        horse.summoner_id = actor.unit_id
        horse.mount_owner_id = actor.unit_id
        horse.is_mount = True
        battle.summon_unit(horse, actor.position, summoner=actor)
        battle.set_mounted_state(actor, horse)


_STATS = {"attack": "攻", "defense": "守", "speed": "速",
          "attack_range": "范", "mana": "魔"}


class HolyWarhorseSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("proud_holy_warhorse", "神圣战骑",
                         "本人轮一次；永久降低所选一项能力1，公开投币。"
                         "正面且范内有合法空格就召一只神圣战骑并再投一次；反面或正面但无合法空格时结束。",
                         max_uses_per_turn=1, target_mode="cell")

    def positions(self, battle: Battle, actor: Unit) -> list[Position]:
        if actor.position is None:
            return []
        with isolated_ids():
            horse = HolyWarhorse(actor.player_id)
            return [cell for cell in battle.cells_within_distance(actor, actor.targeting_range())
                    if not battle.units_at(cell) and battle.can_place_unit(horse, cell, mover=horse)]

    def choices(self, actor: Unit) -> list[str]:
        return [stat for stat in _STATS if actor.stat(stat) > actor.stat_minimums.get(stat, 0.0)]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        choices = self.choices(actor)
        positions = self.positions(battle, actor)
        if not choices or not positions:
            return False, "没有可降低的能力或可召唤格。"
        if payload and ("choice_code" in payload or "cells" in payload or "x" in payload):
            if payload.get("choice_code") not in choices:
                return False, "请选择可降低的一项能力。"
            try:
                cell = self.chosen_position(payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择范内合法落格。"
            if cell not in positions:
                return False, "神圣战骑落格不合法。"
        return True, ""

    @staticmethod
    def chosen_position(payload: dict[str, Any]) -> Position:
        if "cells" in payload:
            cells = payload["cells"]
            if not isinstance(cells, list) or len(cells) != 1:
                raise ActionError("神圣战骑需要一处落格。")
            raw = cells[0]
        else:
            raw = payload
        return Position(int(raw["x"]), int(raw["y"]))

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.positions(battle, actor)
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "choice_pattern", "ordered": False,
                              "choices": [{"code": stat, "label": f"{label}−1",
                                           "patterns": [[cell.to_dict()] for cell in cells]}
                                          for stat, label in _STATS.items() if stat in self.choices(actor)],
                              "choice_prompt": "选择永久降低的一项能力。",
                              "cell_prompt": "选择第一次召唤的落格。"}}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        cells = self.positions(battle, actor)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "choice_code": stat, "cells": [cell.to_dict()]}
                for stat in self.choices(actor) for cell in cells]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @contextmanager
    def ai_candidate_score_scope(self, battle: Battle, actor: Unit):
        token = _warhorse_scoring.set((self, battle, actor, {}))
        try:
            yield
        finally:
            _warhorse_scoring.reset(token)

    def _landing_value(self, battle: Battle, actor: Unit, cell: Position) -> float:
        enemies = [enemy for enemy in battle.enemy_units(actor.player_id)
                   if _present(enemy) and battle.unit_can_be_selected(enemy, actor=actor)[0]]
        if not enemies:
            return -1000.0
        with isolated_ids():
            horse = HolyWarhorse(actor.player_id)
            horse.position = cell
            landings = battle.reachable_positions(horse, max_distance=horse.normal_move_distance(),
                                                   use_movement_cost=True)
        before = min(battle.unit_distance_to_cell(enemy, cell) for enemy in enemies)
        closest = min((battle.unit_distance_to_cell(enemy, landing)
                       for landing in landings for enemy in enemies), default=before)
        best = min(before, closest)
        if best <= 1:
            return 75.0
        if best < before:
            return 58.0 - min(12, best) * 2.0
        return -1000.0

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        cost = {"attack": 28, "defense": 20, "speed": 14, "attack_range": 22, "mana": 12}
        cell = self.chosen_position(payload)
        scope = _warhorse_scoring.get()
        if scope is not None and scope[:3] == (self, battle, actor):
            values = scope[3]
            if cell not in values:
                values[cell] = self._landing_value(battle, actor, cell)
            benefit = values[cell]
        else:
            benefit = self._landing_value(battle, actor, cell)
        sacrifice = str(payload["choice_code"])
        mana_lost = max(0.0, actor.current_mana - max(0.0, actor.max_mana() - 1))
        return benefit - cost[sacrifice] - (12 * mana_lost if sacrifice == "mana" else 0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        stat = str(payload.get("choice_code") or "")
        if stat not in self.choices(actor):
            raise ActionError("所选能力不可降低。")
        first = self.chosen_position(payload)
        if first not in self.positions(battle, actor):
            raise ActionError("神圣战骑首次落格失效。")
        actor.add_status(StatModifierStatus(f"神圣战骑代价·{_STATS[stat]}",
                                            **{("range_delta" if stat == "attack_range" else stat + "_delta"): -1},
                                            description=f"{_STATS[stat]}永久−1。"))
        actor.clamp_mana()
        battle.log_public_event(f"{actor.name} 为神圣战骑永久降低{_STATS[stat]}1。", source=actor)
        while True:
            if not battle.roll_chance(0.5, action_name="神圣战骑投币",
                                      beneficiary_player_id=actor.player_id):
                battle.log_public_event("神圣战骑反面。", source=actor)
                break
            positions = self.positions(battle, actor)
            if not positions:
                battle.log_public_event("神圣战骑正面，但范内没有可召唤空格。", source=actor)
                break
            cell = first if first in positions else min(positions, key=lambda pos: (
                battle.unit_distance_to_cell(actor, pos), pos.y, pos.x))
            horse = HolyWarhorse(actor.player_id)
            battle.summon_unit(horse, cell, summoner=actor)
            battle.log_public_event(f"神圣战骑正面，在({cell.x},{cell.y})召唤一只。", source=actor, target=horse)
        battle.log_public_event("神圣战骑投币结束。", source=actor)


class HeavenConquestSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("proud_heaven_conquest", "天征",
                         "范10；无伤破魔，将命中单位沿直线尽量拉到本人周围。",
                         max_uses_per_battle=1, target_mode="enemy")

    def direct_unit_target_range(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any] | None = None) -> int:
        return 10

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [target for target in battle.enemy_units(actor.player_id)
                if _present(target) and battle.unit_target_in_range_and_line(actor, target, 10)
                and battle.unit_can_be_selected(target, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("target_unit_id"):
            if str(payload["target_unit_id"]) not in {unit.unit_id for unit in self.targets(battle, actor)}:
                return False, "天征目标不合法。"
        return (True, "") if self.targets(battle, actor) else (False, "范内没有对方单位。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for target in targets for cell in battle.unit_cells(target)]),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        return True

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id} for target in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        from wujiang.tactical.rooms.ai_probe import ai_probe_rollback

        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        if target not in self.targets(battle, actor):
            return -1000.0
        recipient = battle.effect_recipient(target)
        before = battle.distance_between_units(actor, recipient)
        if before <= 1:
            return -1000.0
        with ai_probe_rollback(battle):
            self.execute(battle, actor, payload)
            progress = before - battle.distance_between_units(actor, recipient) if _present(recipient) else 0
        return 25.0 + min(6, progress) * 5.0 if progress > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = battle.resolve_declared_target_unit(actor, payload)
        if target not in self.targets(battle, actor):
            return
        target = piercing_nondamage_recipient(battle, actor, target,
                                               action_name=self.name, code=self.code)
        if target is None or not _present(target) or actor.position is None:
            return
        start = target.position
        near = min(battle.unit_cells(actor), key=lambda cell: start.distance_to(cell))
        dx = (near.x > start.x) - (near.x < start.x)
        dy = (near.y > start.y) - (near.y < start.y)
        for steps in range(max(0, battle.distance_between_units(actor, target) - 1), 0, -1):
            landing = start.offset(dx * steps, dy * steps)
            if not battle.in_bounds(landing) or not battle.can_place_unit(target, landing, mover=target):
                continue
            try:
                movement = battle.move_unit(target, landing, via_skill=True, forced=True,
                                            straight_only=True, max_distance=steps, tags={self.code})
            except ActionError:
                continue
            if not movement.cancelled and target.position != start:
                battle.log_public_event(f"{target.name} 被天征拉向{actor.name}。", source=actor, target=target)
            return


class ProudKnightVictory(Trait):
    def __init__(self) -> None:
        super().__init__("骑士傲胜", "本体每击毁一单位，守永久+1、血魔回满并重置所有已使用大招。")
        self.defense_growth = 0

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.defense_growth if stat_name == "defense" else value

    def on_unit_destruction_finalized(self, battle: Battle, destroyed_unit: Unit,
                                      source_unit_id: str | None) -> None:
        owner = self.owner
        if not _present(owner) or source_unit_id != owner.unit_id or destroyed_unit is owner:
            return
        self.defense_growth += 1
        for skill in owner.skills:
            if skill.is_ultimate and skill.uses_this_battle:
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
        owner.heal_fraction(owner.max_health, ignore_effect_immunity=True)
        owner.gain_mana(owner.max_mana())
        battle.log_public_event(f"{owner.name} 击毁单位：守+1，血魔回满，大招重置。",
                                source=owner, target=destroyed_unit)
