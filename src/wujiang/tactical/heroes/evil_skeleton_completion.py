"""R267 source-owned sword, bone area, extra leap and death-turn return."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, Position, QueuedAction, Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.cemetery_poet import PlainBone
from wujiang.tactical.heroes.common import (
    DashMoveSkill, match_payload_pattern, pattern_selection_preview, positions_to_dict,
)


_STATS = {"attack": "攻", "defense": "守", "speed": "速", "attack_range": "范"}


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class SkeletonExtraFlyoverTrait(Trait):
    """A separately owned free leap precedes the printed one-mana use."""

    def __init__(self) -> None:
        super().__init__("白骨额外飞越", "每本人轮额外免费使用一次飞越。")
        self.free_used = False

    def on_owner_turn_start(self, battle: Battle) -> None:
        self.free_used = False

    def extra_turn_skill_use_available(self, battle: Battle, actor: Unit, skill: Skill) -> bool:
        return actor is self.owner and skill.code == "fly_leap" and not self.free_used

    def consume_extra_turn_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> None:
        if actor is self.owner and skill.code == "fly_leap":
            self.free_used = True


class SkeletonSwordDebuff(StatusEffect):
    def __init__(self, stat_name: str, duration: int) -> None:
        super().__init__("邪恶短剑削弱", f"{_STATS[stat_name]}-1，最低1，至下个本人回合末。",
                         duration=duration, tick_scope="owner_turn_end")
        self.stat_name = stat_name

    def modify_stat(self, stat_name: str, value: float) -> float:
        return max(1.0, value - 1) if stat_name == self.stat_name else value


class SkeletonSwordGrowth(StatusEffect):
    def __init__(self, stat_name: str) -> None:
        super().__init__("邪恶短剑成长", f"{_STATS[stat_name]}+1，至本体被破坏。")
        self.stat_name = stat_name

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 1 if stat_name == self.stat_name else value

    def on_owner_removed(self, battle: Battle) -> None:
        if self.owner is not None:
            self.owner.remove_status(self, battle)


def _resolve_sword_piercing(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("skeleton_sword_target") or ""))
    stat = str(queued.payload.get("skeleton_sword_stat") or "")
    growth = str(queued.payload.get("skeleton_sword_growth") or "")
    if not _present(target) or stat not in _STATS or growth not in {"attack", "defense"}:
        return
    checked = battle.validate_target(
        actor, target, action_name="邪恶短剑破魔附效", is_skill=True, is_hostile=True,
        ignore_shield=True, resolve_defenses=False, tags={"skill", "piercing", "skeleton_evil_sword"},
    )
    if checked.cancelled:
        battle.log_public_event(checked.reason, source=actor, target=target)
        return
    if target.total_shields() > 0:
        target.consume_one_shield()
        battle.log_public_event(f"{target.name} 的1层护盾被邪恶短剑附效贯穿并打碎。",
                                source=actor, target=target)
    if target.dodge_charges > 0 and not checked.cannot_evade:
        target.dodge_charges -= 1
        battle.log_public_event(f"{target.name} 闪避了邪恶短剑附效。", source=actor, target=target)
        return
    duration = 2 if battle.unit_belongs_to_current_turn(target) else 1
    target.add_status(SkeletonSwordDebuff(stat, duration), source=actor)
    if actor.alive:
        actor.add_status(SkeletonSwordGrowth(growth), source=actor)
    battle.log_public_event(f"{actor.name} 的邪恶短剑削弱{target.name}的{_STATS[stat]}，"
                            f"自身{_STATS[growth]}+1。", source=actor, target=target)


class SkeletonEvilSwordSkill(Skill):
    public_option_text = "{choice}。敌方削弱持续至下个本人轮末，自身增益保留到被破坏。"
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("skeleton_evil_sword", "邪恶短剑",
                         "每本人轮一次；伤害范内敌将，声明其并列最高的非魔能力-1至下个本人轮末，"
                         "本人所选攻或守+1至被破坏。",
                         max_uses_per_turn=1, target_mode="enemy")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and battle.unit_target_in_range_and_line(actor, unit, actor.targeting_range())]

    @staticmethod
    def highest(target: Unit) -> list[str]:
        values = {stat: target.stat(stat) for stat in _STATS}
        highest = max(values.values())
        return [stat for stat, value in values.items() if value == highest]

    def options(self, target: Unit) -> list[tuple[str, str]]:
        return [(f"{stat}:{growth}", f"削{_STATS[stat]}1，本人{_STATS[growth]}+1")
                for stat in self.highest(target) for growth in ("attack", "defense")]

    def selected(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> tuple[Unit, str, str]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        code = str(payload.get("option_code") or "")
        if target not in self.targets(battle, actor) or code not in dict(self.options(target)):
            raise ActionError("邪恶短剑须选择合法目标、其并列最高能力及自身增值。")
        stat, growth = code.split(":", 1)
        return target, stat, growth

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "范内没有可攻击目标。"
        if payload and payload.get("target_unit_id"):
            try:
                self.selected(battle, actor, payload)
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict(cell for target in targets
                                           for cell in battle.unit_cells(target)),
                "target_unit_ids": [target.unit_id for target in targets],
                "secondary_cells": [], "requires_target": True,
                "selection": {"mode": "option", "requires_unit": True,
                              "prompt": "先点击目标，再选择削弱的能力与自身成长。",
                              "options_by_target": {target.unit_id: [
                                  {"code": code, "label": label}
                                  for code, label in self.options(target)] for target in targets}}}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [target] if target in self.targets(battle, actor) else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": target.unit_id, "option_code": code}
                for target in self.targets(battle, actor) for code, _ in self.options(target)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            target, stat, growth = self.selected(battle, actor, payload)
        except ActionError:
            return -1000.0
        if target.magic_immunity:
            return -1000.0
        damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
        return 22.0 + 80.0 * min(target.current_hp, damage) + (12.0 if growth == "attack" else 8.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target, stat, growth = self.selected(battle, actor, payload)
        damage = battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
            action_name=self.name, tags={"skill", self.code, "dark"},
        ))
        if not target.alive or (damage.cancelled and not damage.shield_consumed):
            return
        battle.queue_skill_effect_action(
            actor=actor, display_name="邪恶短剑破魔附效", effect_code="skeleton_evil_sword_piercing",
            payload={"skeleton_sword_target": target.unit_id,
                     "skeleton_sword_stat": stat, "skeleton_sword_growth": growth},
            target_units=[target], include_cell_units=False, hostile=True,
            effect_resolver=_resolve_sword_piercing,
        )


class SkeletonBonePunchSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("skeleton_bone_punch", "白骨拳。冥界巴士",
                         "本战一次；范3内选起格扩成边缘可截断的5×5，先按当前攻伤区域单位，"
                         "再以白骨填满合法空格。", max_uses_per_battle=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if actor.position is None:
            return []
        seen = set()
        patterns = []
        for start in battle.cells_within_distance(actor, 3):
            cells = [cell for dy in range(5) for dx in range(5)
                     if battle.in_bounds(cell := Position(start.x + dx, start.y + dy))]
            key = tuple(sorted((cell.x, cell.y) for cell in cells))
            if key and key not in seen:
                seen.add(key)
                patterns.append(cells)
        return patterns

    def selected_cells(self, battle: Battle, actor: Unit,
                       payload: dict[str, Any]) -> list[Position]:
        return (battle.payload_positions(payload, "declared_skeleton_punch_cells")
                or match_payload_pattern(payload, self.patterns(battle, actor)))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "范3内没有白骨拳起格。"
        if payload and "cells" in payload:
            try:
                self.selected_cells(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择从范3起格扩散的区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        result = pattern_selection_preview(self.patterns(battle, actor))
        result.update({"target_unit_ids": [], "secondary_cells": [], "requires_target": True})
        return result

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.selected_cells(battle, actor, payload)
        return {"declared_skeleton_punch_cells": positions_to_dict(cells),
                "declared_skeleton_punch_targets": [unit.unit_id for unit in
                    battle.effect_units_at_cells(cells)]}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.selected_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        ids = payload.get("declared_skeleton_punch_targets")
        if isinstance(ids, list):
            return [unit for unit_id in ids if _present(unit := battle.units.get(str(unit_id)))]
        return list(battle.effect_units_at_cells(self.selected_cells(battle, actor, payload)))

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.selected_cells(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        selected = set(cells)
        if not any(selected.intersection(battle.unit_cells(enemy))
                   for enemy in battle.enemy_units(actor.player_id)
                   if _present(enemy) and not enemy.is_clone):
            return -1000.0
        score = sum(3.0 for cell in cells if not battle.units_at(cell))
        for unit in battle.effect_units_at_cells(cells):
            if unit.is_clone:
                continue
            impact = min(unit.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), unit.stat("defense"))) * 100.0
            if unit is actor and impact + 1e-9 >= actor.current_hp * 100.0:
                score -= 1000.0
            score += impact if unit.player_id != actor.player_id else -impact * 1.5
        return score + 16.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.selected_cells(battle, actor, payload)
        selected = set(cells)
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if not _present(target) or not selected.intersection(battle.unit_cells(target)) or target.is_clone:
                continue
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"),
                is_skill=True, action_name=self.name, tags={"skill", self.code, "dark"},
            ))
        if not actor.alive:
            return
        created = 0
        for cell in cells:
            if battle.units_at(cell):
                continue
            bone = PlainBone(actor.player_id)
            if not battle.can_place_unit(bone, cell, mover=bone):
                continue
            battle.summon_unit(bone, cell, summoner=actor)
            created += 1
        battle.log_public_event(f"{actor.name} 的冥界巴士在区域内召唤{created}只白骨。", source=actor)


class SkeletonDeathBone(PlainBone):
    hero_code = "skeleton_death_bone"
    supplies_hero_turn_slot = True

    def __init__(self, player_id: int, owner_id: str, death_area: set[Position]) -> None:
        self.death_owner_id = owner_id
        self.death_area = frozenset(death_area)
        super().__init__(player_id)

    def build_traits(self) -> list[Trait]:
        return [SkeletonDeathBoneClock(self.death_owner_id, self.death_area)]


class SkeletonDeathBoneClock(Trait):
    ai_optional_choice_owned = True
    requires_turn_start_choice = True

    def __init__(self, source_unit_id: str, death_area: frozenset[Position]) -> None:
        super().__init__("白骨继承轮槽", "本体破坏后保留其本人轮槽；第3次本人轮初可牺牲本骨令本体满状态复活。")
        self.source_unit_id = source_unit_id
        self.death_area = death_area
        self.owner_turn_starts = 0

    def on_owner_turn_start(self, battle: Battle) -> None:
        bone = self.owner
        if not _present(bone):
            return
        self.owner_turn_starts += 1
        if self.owner_turn_starts != 3 or bone.position not in self.death_area:
            return
        body = next((unit for unit in battle.destroyed_units
                     if unit.unit_id == self.source_unit_id and not unit.alive), None)
        if (body is None or not battle.unit_entry_allowed(body)[0]
                or not battle.can_place_unit(body, bone.position, ignore=bone, mover=body)):
            return
        choice = battle.optional_position_choice(
            bone, [bone.unit_id], action_name="白骨：选择原划区内的白骨使本体复活",
            kind="required_unit_selection",
            choice_context={"skeleton_return": self.source_unit_id,
                            "option_labels": {bone.unit_id: bone.name}},
        )
        if choice != bone.unit_id:
            return
        destination = bone.position
        with battle.defer_win_condition():
            bone.current_hp = 0
            bone.alive = False
            battle.cleanup_dead_units()
            if not battle.restore_destroyed_body(
                    body, destination, mana=body.max_mana(), action_name="由白骨复活"):
                return
            body.current_hp = body.max_health
            battle.replace_hero_turn_slot(bone.unit_id, body.unit_id)
            battle.active_turn_unit_id = body.unit_id
            body.refresh_for_turn(battle)
            battle.log_public_event(f"{body.name} 牺牲白骨，在第3个本人回合开始满状态复活。",
                                    source=body, target=body)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if ((prompt.get("choice_context") or {}).get("skeleton_return") != self.source_unit_id
                or actor is not self.owner):
            return None
        return 200.0 if choice == actor.unit_id else -1000.0

    def on_owner_removed(self, battle: Battle) -> None:
        bone = self.owner
        if bone is not None:
            battle.replace_hero_turn_slot(bone.unit_id, self.source_unit_id)


class SkeletonDeathReturnTrait(Trait):
    def __init__(self) -> None:
        super().__init__("白骨死亡归来", "被破坏后原格留一只可操作的白骨；第3个本人轮初在原划3×3内牺牲白骨并满状态复活。")

    def on_owner_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is None or owner.alive or owner.last_position is None or battle.winner is not None:
            return
        origin = owner.last_position
        area = {cell for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                if battle.in_bounds(cell := Position(origin.x + dx, origin.y + dy))}
        bone = SkeletonDeathBone(owner.player_id, owner.unit_id, area)
        bone.owner_seat_id = getattr(owner, "owner_seat_id", None)
        if not battle.can_place_unit(bone, origin, mover=bone):
            return
        battle.add_unit(bone, origin)
        battle.replace_hero_turn_slot(owner.unit_id, bone.unit_id)
        battle.log_public_event(f"{owner.name} 被破坏，在原格留下白骨并保留本人轮槽。",
                                source=owner, target=bone)
