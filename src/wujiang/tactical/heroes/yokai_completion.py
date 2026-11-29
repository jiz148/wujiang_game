"""R084's answered path attack, delayed relocation, copy, and ghost parade."""

from __future__ import annotations

from copy import copy, deepcopy
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, Skill, Stats, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero, build_unit_id
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.element_hunter import SummonLifetimeStatus
from wujiang.tactical.heroes.mechanics.clone_split import maybe_swap_new_clones
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and unit.position is not None and not unit.banished


def _copy_component(component: Any) -> Any:
    result = copy(component)
    result.__dict__ = deepcopy({key: value for key, value in component.__dict__.items()
                                if key != "owner"})
    return result


def _adjacent_positions(battle: Battle, target: Unit, probe: Unit) -> list[Position]:
    occupied = set(battle.unit_cells(target))
    neighbors = {cell for body in occupied for cell in battle.neighbors(body)} - occupied
    return [cell for cell in sorted(neighbors, key=lambda item: (item.y, item.x))
            if battle.can_place_unit(probe, cell, ignore=probe, mover=probe)]


class YokaiStabSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("yokai_stab", "秘术。刺",
                         "每3本人轮一次；从身体起选连续7格、可任意转向且不重叠的路径，沿途单位各受一次当前攻技能伤，本人不移动。",
                         cooldown_turns=3, target_mode="cell")

    def paths(self, battle: Battle, actor: Unit) -> list[tuple[Position, ...]]:
        """Bounded AI search; the player may draw any legal path."""
        if not _present(actor):
            return []
        body = set(battle.unit_cells(actor))
        targets = [unit for unit in battle.all_units() if _present(unit) and unit is not actor
                   and (unit.player_id == actor.player_id
                        or battle.unit_can_be_selected(unit, actor=actor)[0])]
        target_cells = [(unit, set(battle.unit_cells(unit))) for unit in targets]
        frontier: list[tuple[Position, ...]] = [(cell,) for cell in body]
        for depth in range(1, 8):
            extended = [(*path, cell) for path in frontier for cell in battle.neighbors(path[-1])
                        if cell not in body and cell not in path]
            if depth == 7:
                return [path[1:] for path in extended]
            scored = []
            for path in extended:
                covered = set(path[1:])
                hits = sum((1 if unit.player_id != actor.player_id else -2)
                           for unit, cells in target_cells if covered & cells)
                nearest = min((min(path[-1].distance_to(cell) for cell in cells)
                               for unit, cells in target_cells if unit.player_id != actor.player_id),
                              default=8)
                scored.append((hits * 20 - nearest * 3, path))
            scored.sort(key=lambda item: item[0], reverse=True)
            frontier = [path for _, path in scored[:96]]
            if not frontier:
                return []
        return []

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        raw = payload.get("cells")
        if not isinstance(raw, list) or len(raw) != 7:
            raise ActionError("秘术。刺必须选择连续且不重叠的7格。")
        try:
            cells = [Position(int(item["x"]), int(item["y"])) for item in raw]
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("秘术。刺路径格式无效。") from exc
        used = set(battle.unit_cells(actor))
        previous = used
        for cell in cells:
            if cell in used or not battle.in_bounds(cell) or not any(
                    cell in battle.neighbors(origin) for origin in previous):
                raise ActionError("秘术。刺路径必须逐格相连，不能重叠。")
            used.add(cell)
            previous = {cell}
        return cells

    @staticmethod
    def has_legal_path(battle: Battle, actor: Unit) -> bool:
        body = set(battle.unit_cells(actor))

        def search(here: Position, used: set[Position], remaining: int) -> bool:
            if remaining == 0:
                return True
            return any(search(cell, used | {cell}, remaining - 1)
                       for cell in battle.neighbors(here) if cell not in used)

        return any(search(cell, body, 7) for cell in body)

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("cells") is not None:
            try:
                self.selected_cells(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        elif not self.has_legal_path(battle, actor):
            return False, "场上没有合法的七格路径。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        all_cells = {Position(x, y) for x in range(battle.width) for y in range(battle.height)}
        all_cells -= set(battle.unit_cells(actor))
        targets = [unit.unit_id for unit in battle.all_units()
                   if _present(unit) and set(battle.unit_cells(unit)) & all_cells
                   and (unit.player_id == actor.player_id
                        or battle.unit_can_be_selected(unit, actor=actor)[0])]
        return {"cells": positions_to_dict(all_cells), "target_unit_ids": targets,
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "skill_path", "max_steps": 7,
                              "instruction": "从身体旁逐格画出恰好7格连续、不重叠的攻击路径。"}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        cells = self.selected_cells(battle, actor, payload)
        return [unit for unit in battle.effect_units_at_cells(cells) if unit is not actor]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.selected_cells(battle, actor, payload)
        return {"declared_yokai_stab_cells": positions_to_dict(cells),
                "declared_yokai_stab_ids": [unit.unit_id for unit in
                                           self.get_target_units_for_payload(battle, actor, payload)]}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = battle.payload_positions(payload, "declared_yokai_stab_cells")
        if not cells:
            cells = self.selected_cells(battle, actor, payload)
        ids = payload.get("declared_yokai_stab_ids", [])
        for unit_id in ids:
            target = battle.units.get(str(unit_id))
            if not _present(target) or not set(cells) & set(battle.unit_cells(target)):
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"),
                is_skill=True, action_name=self.name, tags={"skill", self.code},
            ))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = []
        for path in self.paths(battle, actor):
            payload = {"type": "skill", "unit_id": actor.unit_id,
                       "skill_code": self.code, "cells": positions_to_dict(path)}
            value = self.ai_payload_value(battle, actor, payload)
            if value > 0:
                ranked.append((value, payload))
        ranked.sort(key=lambda item: item[0], reverse=True)
        return [payload for _, payload in ranked[:8]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any,
                                       preview_patterns: list[Any]) -> str | None:
        return "no_profitable_yokai_stab_path"

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = set(self.selected_cells(battle, actor, payload))
        except ActionError:
            return -1000.0
        score = 0.0
        for target in battle.all_units():
            if not _present(target) or target is actor or not cells & set(battle.unit_cells(target)):
                continue
            if target.player_id != actor.player_id and not battle.unit_can_be_selected(target, actor=actor)[0]:
                continue
            if target.magic_immunity or getattr(target, "skill_damage_immunity", False):
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            value = (min(target.current_hp, damage) * 65.0 if not target.total_shields()
                     else 12.0)
            score += value if target.player_id != actor.player_id else -value * 2
        return score - 7.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0


class YokaiMovePending(StatusEffect):
    ai_optional_choice_owned = True
    requires_damage_choice = True

    def __init__(self, target_id: str) -> None:
        super().__init__("秘术。移预告", "施放后第3个本人回合开始时移动到指定单位周围。")
        self.target_id = target_id
        self.turn_starts = 0

    def landings(self, battle: Battle) -> list[Position]:
        owner = self.owner
        target = battle.units.get(self.target_id)
        if not _present(owner) or not _present(target):
            return []
        return _adjacent_positions(battle, target, owner)

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        self.turn_starts += 1
        if self.turn_starts < 3 or not _present(owner):
            return
        cells = self.landings(battle)
        if not cells:
            owner.remove_status(self, battle)
            battle.log_public_event("秘术。移的目标或周围落格已不存在。", source=owner)
            return
        choices = [f"{cell.x},{cell.y}" for cell in cells]
        chosen = battle.optional_position_choice(
            owner, choices, action_name="秘术。移：选择目标周围落格",
            kind="required_placement",
            choice_context={"yokai_move": owner.unit_id,
                            "target_unit_id": self.target_id,
                            "placement_cells": positions_to_dict(cells)},
        )
        if chosen not in choices:
            return
        owner.remove_status(self, battle)
        destination = cells[choices.index(chosen)]
        try:
            battle.move_unit(owner, destination, via_skill=True, allow_anywhere=True,
                             tags={"skill", "yokai_move"})
        except ActionError:
            battle.log_public_event("秘术。移的落格已不合法。", source=owner)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if actor is not self.owner or (prompt.get("choice_context") or {}).get("yokai_move") != actor.unit_id:
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        if cell not in self.landings(battle):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        return 30.0 - min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=8) * 4.0


class YokaiMoveSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    is_displacement_skill = True
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("yokai_move", "秘术。移",
                         "每3本人轮一次；选择当前范内单位，施放后第3个本人回合开始时移动到其周围。",
                         cooldown_turns=3, target_mode="unit")

    def moves_owner_on_use(self, battle: Battle, actor: Unit,
                           payload: dict[str, Any] | None) -> bool:
        return False

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if _present(unit) and battle.distance_between_units(actor, unit) <= actor.targeting_range()
                and (unit.player_id == actor.player_id
                     or battle.unit_can_be_selected(unit, actor=actor)[0])]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        targets = self.targets(battle, actor)
        if not targets:
            return False, "当前范内没有可选单位。"
        if payload and payload.get("target_unit_id") and not any(
                unit.unit_id == payload["target_unit_id"] for unit in targets):
            return False, "秘术。移的目标不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for unit in targets
                                           for cell in battle.unit_cells(unit)),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return []  # The marked unit is a future anchor, not a recipient now.

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = next((unit for unit in self.targets(battle, actor)
                       if unit.unit_id == payload.get("target_unit_id")), None)
        if target is None:
            return
        old = actor.get_status("秘术。移预告")
        if old is not None:
            actor.remove_status(old, battle)
        actor.add_status(YokaiMovePending(target.unit_id), source=actor)
        battle.log_public_event(f"{actor.name} 锚定 {target.name}，第三个本人回合开始时将移动到其周围。",
                                source=actor, target=target)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        if actor.has_status("秘术。移预告"):
            return []
        return [{"type": "skill", "unit_id": actor.unit_id,
                 "skill_code": self.code, "target_unit_id": unit.unit_id,
                 "x": unit.position.x, "y": unit.position.y}
                for unit in self.targets(battle, actor) if unit is not actor]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_empty_payload_filter_reason(self, context: Any,
                                       preview_patterns: list[Any]) -> str | None:
        return ("delayed_relocation_already_pending"
                if context.actor.has_status("秘术。移预告")
                else "no_profitable_relocation_anchor")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        target = next((unit for unit in self.targets(battle, actor)
                       if unit.unit_id == payload.get("target_unit_id")), None)
        if target is None or actor.has_status("秘术。移预告"):
            return -1000.0
        return 22.0 if target.player_id != actor.player_id else 8.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


def _sync_copy_skill_uses(battle: Battle, actor: Unit) -> None:
    """Keep each live pair's per-turn, battle and cooldown ledgers identical."""
    root_id = str(getattr(actor, "yokai_root_id", actor.unit_id))
    root = battle.units.get(root_id)
    if root is None:
        return
    copies = [unit for unit in battle.all_units()
              if getattr(unit, "yokai_root_id", None) == root_id and unit.alive]
    for code in {skill.code for skill in root.skills}:
        source = next((skill for skill in actor.skills if skill.code == code), None)
        if source is None:
            continue
        for unit in [root, *copies]:
            target = next((skill for skill in unit.skills if skill.code == code), None)
            if target is None or target is source:
                continue
            target.uses_this_turn = source.uses_this_turn
            target.uses_this_battle = source.uses_this_battle
            target.cooldown_remaining = source.cooldown_remaining
            target._uses_turn_number = source._uses_turn_number


class YokaiSharedUsageTrait(Trait):
    def __init__(self) -> None:
        super().__init__("化身共用技能次数", "本体与化身共用每轮、每场的技能次数及冷却。")

    def on_own_skill_prepaid(self, battle: Battle, actor: Unit, skill: Skill,
                             *, used_extra_turn_use: bool = False) -> None:
        if actor is self.owner:
            _sync_copy_skill_uses(battle, actor)


class YokaiTransformStatus(StatusEffect):
    def __init__(self, copy_id: str) -> None:
        super().__init__("秘术。化", "攻守速各+1，持续3本人轮；复制体与本人共用魔及技能次数。",
                         duration=3, tick_scope="owner_turn_end")
        self.copy_id = copy_id

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name in {"attack", "defense", "speed"} else value

    def on_removed(self, battle: Battle) -> None:
        copy_unit = battle.units.get(self.copy_id)
        if copy_unit is not None and copy_unit.alive:
            copy_unit.alive = False
            battle.cleanup_dead_units()
            battle.log_public_event(f"{copy_unit.name} 的秘术。化期限结束。", source=self.owner,
                                    target=copy_unit)


class YokaiReplica(AbstractHero):
    hero_code = "yokai_replica"
    sync_health_with_source = True

    def __init__(self, source: Unit, *, probe: bool = False) -> None:
        self.hero_name = source.name
        self.hero_title = source.title
        self.role = source.role
        self.attribute = source.attribute
        self.race = source.race
        self.level = source.level
        self.base_stats = Stats(
            attack=source.stat("attack"), defense=source.stat("defense"),
            speed=source.stat("speed"), attack_range=source.targeting_range(),
            mana=source.max_mana(),
        )
        self.base_footprint_offsets = list(source.base_footprint_offsets)
        self.footprint_offsets = list(source.footprint_offsets)
        self.max_health = source.max_health
        self.raw_skill_text = source.raw_skill_text
        self.raw_trait_text = source.raw_trait_text
        self.yokai_root_id = str(getattr(source, "yokai_root_id", source.unit_id))
        self._copied_skills = [_copy_component(skill) for skill in source.skills
                               if skill.code != "yokai_transform"]
        self._copied_traits = [_copy_component(trait) for trait in source.traits]
        super().__init__(source.player_id,
                         unit_id=("yokai-replica-probe" if probe else build_unit_id("yokai_replica")),
                         is_summon=True, is_clone=True)
        self.current_hp = source.current_hp
        self.current_mana = source.current_mana
        self.mana_points = source.mana_points
        self.turn_ready = True

    def build_skills(self) -> list[Skill]:
        return self._copied_skills

    def build_traits(self) -> list[Trait]:
        return self._copied_traits

    def has_independent_clone_actions(self, battle: Battle) -> bool:
        return True

    def clone_dissolves_from_skill_effect(self) -> bool:
        return False

    def clone_dissolves_on_damage(self, ctx: DamageContext) -> bool:
        return False

    @property
    def current_mana(self) -> float:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        root = battle.units.get(self.yokai_root_id) if battle is not None else None
        return root.current_mana if root is not None else self.__dict__.get("_own_mana", 0.0)

    @current_mana.setter
    def current_mana(self, value: float) -> None:
        ref = getattr(self, "_battle_ref", None)
        battle = ref() if ref is not None else None
        root = battle.units.get(self.yokai_root_id) if battle is not None else None
        if root is not None:
            root.current_mana = value
        else:
            self.__dict__["_own_mana"] = value


class YokaiTransformSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("yokai_transform", "秘术。化",
                         "大招；攻守速各+1持续3本人轮，并在身边复制自己；共用魔与所有技能次数，重施先毁旧复制体。",
                         max_uses_per_battle=1, target_mode="cell")

    def probe(self, actor: Unit) -> YokaiReplica:
        return YokaiReplica(actor, probe=True)

    def landings(self, battle: Battle, actor: Unit) -> list[Position]:
        probe = self.probe(actor)
        body = set(battle.unit_cells(actor))
        candidates = {cell for origin in body for cell in battle.neighbors(origin)} - body
        old = actor.get_status("秘术。化")
        old_copy = battle.units.get(old.copy_id) if isinstance(old, YokaiTransformStatus) else None
        return [cell for cell in sorted(candidates, key=lambda item: (item.y, item.x))
                if battle.can_place_unit(probe, cell, ignore=old_copy, mover=probe)]

    def selected(self, battle: Battle, actor: Unit,
                 payload: dict[str, Any]) -> Position:
        try:
            cell = Position(int(payload["x"]), int(payload["y"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ActionError("秘术。化需要选择复制体落格。") from exc
        if cell not in self.landings(battle, actor):
            raise ActionError("秘术。化的复制体落格不合法。")
        return cell

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.landings(battle, actor):
            return False, "身边没有合法的化身落格。"
        if payload and payload.get("x") is not None:
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.landings(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        old = actor.get_status("秘术。化")
        if old is not None:
            actor.remove_status(old, battle)
        try:
            cell = self.selected(battle, actor, payload)
        except ActionError:
            battle.log_public_event("秘术。化的落格已被占用。", source=actor)
            return
        actor.add_status(YokaiTransformStatus(""), source=actor)
        copy_unit = YokaiReplica(actor)
        battle.summon_unit(copy_unit, cell, summoner=actor)
        copy_unit.turn_ready = True
        swapped = maybe_swap_new_clones(battle, actor, [copy_unit])
        status = actor.get_status("秘术。化")
        if isinstance(status, YokaiTransformStatus):
            status.copy_id = copy_unit.unit_id
        _sync_copy_skill_uses(battle, actor)
        battle.log_public_event(f"{actor.name} 化身，复制体出现在 ({cell.x},{cell.y})"
                                + ("，并与己方同名分身换位。" if swapped else "。"),
                                source=actor, target=copy_unit)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        cells = sorted(self.landings(battle, actor),
                       key=lambda cell: self._landing_value(battle, actor, cell), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in cells[:4]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    @staticmethod
    def _landing_value(battle: Battle, actor: Unit, cell: Position) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        return 100.0 - min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=8) * 5.0

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cell = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        return self._landing_value(battle, actor, cell)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)


class YokaiGhostMirrorTrait(Trait):
    def __init__(self, source_id: str) -> None:
        super().__init__("厉鬼映照", "除魔固定为0外，能力值始终跟随召唤者。")
        self.source_id = source_id

    def modify_stat(self, stat_name: str, value: float) -> float:
        if stat_name == "mana":
            return 0.0
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if ref is not None else None
        source = battle.units.get(self.source_id) if battle is not None else None
        return source.stat(stat_name) if source is not None else value


class YokaiGhost(AbstractHero):
    hero_code = "yokai_ghost"
    hero_name = "厉鬼"
    role = "召唤物"
    base_stats = Stats(attack=1, defense=1, speed=1, attack_range=1, mana=0)

    def __init__(self, source: Unit, *, probe: bool = False) -> None:
        self.attribute = source.attribute
        self.race = source.race
        self.level = source.level
        self.base_stats = Stats(attack=source.stat("attack"), defense=source.stat("defense"),
                                speed=source.stat("speed"), attack_range=source.targeting_range(), mana=0)
        self.max_health = source.max_health
        self.source_id = source.unit_id
        super().__init__(source.player_id,
                         unit_id=("yokai-ghost-probe" if probe else build_unit_id("yokai_ghost")),
                         is_summon=True)
        self.current_mana = 0

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [YokaiGhostMirrorTrait(self.source_id)]


class YokaiNightParadeSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    requires_damage_choice = True

    def __init__(self) -> None:
        super().__init__("yokai_night_parade", "妖术。百鬼夜行",
                         "每3本人轮一次；公开掷六面骰，依次在周围合法格召唤至多骰数只厉鬼；厉鬼当轮能行动、魔0，3轮后消失。",
                         cooldown_turns=3, target_mode="self")

    def landings(self, battle: Battle, actor: Unit) -> list[Position]:
        return _adjacent_positions(battle, actor, YokaiGhost(actor, probe=True))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        return (ok, reason) if not ok or self.landings(battle, actor) else (False, "身边没有厉鬼落格。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.landings(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": False}

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        count = (3 if direct_scoring() or getattr(battle, "_ai_probe_active", False)
                 else battle.roll_die(6, action_name="百鬼夜行六面骰",
                                      beneficiary_player_id=actor.player_id))
        battle.log_public_event(f"{actor.name} 百鬼夜行掷出 {count} 点。", source=actor)
        created = 0
        for index in range(count):
            cells = self.landings(battle, actor)
            if not cells:
                break
            choices = [f"{cell.x},{cell.y}" for cell in cells]
            chosen = battle.optional_position_choice(
                actor, choices, action_name="百鬼夜行：选择厉鬼落格",
                kind="required_placement",
                choice_context={"yokai_parade": actor.unit_id, "ghost_index": index,
                                "placement_cells": positions_to_dict(cells)},
            )
            if chosen not in choices:
                return
            cell = cells[choices.index(chosen)]
            ghost = YokaiGhost(actor)
            battle.summon_unit(ghost, cell, summoner=actor)
            ghost.add_status(SummonLifetimeStatus(rounds=3,
                             expire_log="{unit} 的百鬼夜行期限结束。"), source=actor)
            ghost.turn_ready = True
            created += 1
        battle.log_public_event(f"百鬼夜行实际召唤 {created} 只厉鬼。", source=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return ([{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]
                if self.landings(battle, actor) else [])

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        return 25.0 * min(3.5, len(self.landings(battle, actor))) if self.landings(battle, actor) else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or
                (prompt.get("choice_context") or {}).get("yokai_parade") != actor.unit_id):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        if cell not in self.landings(battle, actor):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        return 80.0 - min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=8) * 5.0
