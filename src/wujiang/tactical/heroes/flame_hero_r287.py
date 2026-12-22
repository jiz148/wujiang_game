"""R287 Flame Hero: flying fist, flaming flyover and persistent traits."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, DamageContext, Position, QueuedAction, Skill, Stats, Trait, Unit
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import DashMoveSkill, StatModifierStatus, payload_position, positions_to_dict


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class FlameHeroFormStatus(StatModifierStatus):
    def __init__(self) -> None:
        super().__init__("炎人。变形", attack_delta=-3, speed_delta=3,
                         description="开启时攻-3、速+3。")


class FlameHeroFormSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("flame_hero_form", "炎人。变形",
                         "开关技能：每本人回合一次，只能在回合开始使用；开启时攻-3、速+3。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if actor.actions_taken_this_turn or actor.moved_this_turn or actor.attacks_used:
            return False, "炎人。变形只能在本人回合开始时切换。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        enemies = [unit for unit in battle.enemy_units(actor.player_id)
                   if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        if not enemies or actor.position is None:
            return -1000.0
        nearest = min(battle.distance_between_units(actor, enemy) for enemy in enemies)
        if actor.has_status("炎人。变形"):
            return 50.0 if nearest <= actor.targeting_range() + 2 else -1000.0
        old_reach = actor.normal_move_distance() + actor.targeting_range()
        return 35.0 if nearest > old_reach else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        old = actor.get_status("炎人。变形")
        if old is not None:
            actor.remove_status(old, battle)
            battle.log_public_event(f"{actor.name} 解除炎人变形，攻与速恢复。", source=actor)
        else:
            actor.add_status(FlameHeroFormStatus(), source=actor)
            battle.log_public_event(f"{actor.name} 进入炎人变形，攻-3、速+3。", source=actor)


class FlameFlyingFist(AbstractHero):
    hero_code = "flame_flying_fist"
    hero_name = "飞拳"
    role = "召唤物"
    attribute = "火"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=3, defense=999, speed=0, attack_range=1, mana=0)
    stat_minimums = {"speed": 0, "mana": 0}
    raw_skill_text = ""
    raw_trait_text = "守无限；不能移动。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.cannot_move = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return []


def _owned_fist(battle: Battle, actor: Unit) -> FlameFlyingFist | None:
    return next((unit for unit in battle.all_units()
                 if isinstance(unit, FlameFlyingFist) and unit.summoner_id == actor.unit_id
                 and _present(unit)), None)


def _between_cells(start: Position, end: Position) -> list[Position]:
    """The continuous grid line between any two chosen cells, without endpoints."""
    dx, dy = end.x - start.x, end.y - start.y
    steps = max(abs(dx), abs(dy))
    if steps <= 1:
        return []
    return list(dict.fromkeys(Position(start.x + round(dx * index / steps),
                                   start.y + round(dy * index / steps))
                              for index in range(1, steps)))


def _resolve_fist_line(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("fist_target_id") or ""))
    cells = {Position(int(cell["x"]), int(cell["y"]))
             for cell in queued.payload.get("fist_between_cells", [])}
    if (not _present(actor) or not _present(target)
            or not set(battle.unit_cells(target)).intersection(cells)):
        return
    power = queued.payload.get("attack_power", queued.payload.get("fist_distance"))
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=float(power),
        is_skill=True, action_name="飞拳沿线", tags={"skill", "flame_flying_fist", "fire"},
    ))


class FlameFlyingFistSkill(Skill):
    public_summon_type = FlameFlyingFist
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("flame_flying_fist", "飞拳",
                         "范6；每本人轮最多2次，沿线伤害按与拳的距离作为攻结算。无拳时选格召拳并沿线伤；已有拳时破坏旧拳并再沿线伤，不召新拳。",
                         max_uses_per_turn=2, target_mode="cell")

    def cells(self, battle: Battle, actor: Unit, *, public: bool = False) -> list[Position]:
        old = _owned_fist(battle, actor)
        if old is not None:
            return [old.position] if old.position is not None else []
        body = battle.unit_cells(actor)
        if not body:
            return []
        probe = FlameFlyingFist(actor.player_id)
        cells = []
        for x in range(battle.width):
            for y in range(battle.height):
                cell = Position(x, y)
                if cell in body or min(origin.distance_to(cell) for origin in body) > 6:
                    continue
                if battle.can_place_unit(probe, cell, mover=probe,
                                         allow_stealth_overlap=public):
                    cells.append(cell)
        return cells

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.cells(battle, actor, public=not bool(payload and "x" in payload)):
            return False, "没有飞拳的合法落格或旧拳。"
        if payload and ("x" in payload or "y" in payload):
            try:
                cell = Position(int(payload["x"]), int(payload["y"]))
            except (KeyError, TypeError, ValueError):
                return False, "请选择飞拳位置。"
            if cell not in self.cells(battle, actor):
                return False, "飞拳位置已失效。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        cells = self.cells(battle, actor, public=True)
        return {"cells": positions_to_dict(cells), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.cells(battle, actor, public=True)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not self.can_use(battle, actor, payload)[0] or actor.position is None:
            return -1000.0
        cell = Position(int(payload["x"]), int(payload["y"]))
        between = _between_cells(actor.position, cell)
        power = actor.position.distance_to(cell)
        score = 20.0 if _owned_fist(battle, actor) is None else -12.0
        for unit in battle.effect_units_at_cells(between):
            if not _present(unit):
                continue
            damage = min(unit.current_hp, battle.damage_rule.calculate_damage(power, unit.stat("defense")))
            if unit.player_id != actor.player_id:
                if battle.unit_can_be_selected(unit, actor=actor)[0]:
                    score += damage * 95.0
            else:
                score -= damage * 150.0
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if actor.position is None:
            raise ActionError("飞拳本体不在场上。")
        old = _owned_fist(battle, actor)
        cell = old.position if old is not None else payload_position(payload)
        if cell is None:
            raise ActionError("飞拳缺少位置。")
        if old is None:
            fist = FlameFlyingFist(actor.player_id)
            fist.summoner_id = actor.unit_id
            battle.summon_unit(fist, cell, summoner=actor)
            battle.log_public_event(f"{actor.name} 在所选位置召唤飞拳。", source=actor, target=fist)
        else:
            old.alive = False
            battle.cleanup_dead_units()
            battle.log_public_event(f"{actor.name} 再用飞拳，旧飞拳破坏且不召新拳。", source=actor)
        between = _between_cells(actor.position, cell)
        power = actor.position.distance_to(cell)
        for target in list(battle.effect_units_at_cells(between)):
            if target is actor or not _present(target):
                continue
            battle.queue_skill_effect_action(
                actor=actor, display_name="飞拳沿线", effect_code="flame_flying_fist_line",
                payload={"fist_target_id": target.unit_id, "attack_power": power,
                         "fist_between_cells": positions_to_dict(between)},
                target_units=[target], include_cell_units=False,
                hostile=target.player_id != actor.player_id,
                effect_resolver=_resolve_fist_line,
            )


def _resolve_flame_flyover_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("flame_flyover_target_id") or ""))
    if not _present(actor) or not _present(target):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=float(queued.payload["flame_flyover_power"]),
        is_skill=True, action_name="火焰飞越", tags={"skill", "flame_flyover", "fire"},
    ))


class FlameFlyoverSkill(DashMoveSkill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("flame_flyover", "火焰飞越",
                         "飞越：费1魔、每本人轮一次、直线飞行恰3格；经过单位按当前攻受技能伤，同轮每目标最多一次。",
                         max_distance=3, exact_distance=3, mana_cost=1,
                         max_uses_per_turn=1, straight_only=True, ignore_units=True)
        self.hit_this_owner_turn: set[str] = set()

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        self.hit_this_owner_turn.clear()

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell["x"], "y": cell["y"]}
                for cell in self.preview(battle, actor)["cells"]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if actor.position is None or not self.can_use(battle, actor, payload)[0]:
            return -1000.0
        destination = payload_position(payload)
        if destination is None:
            return -1000.0
        dx = (destination.x > actor.position.x) - (destination.x < actor.position.x)
        dy = (destination.y > actor.position.y) - (destination.y < actor.position.y)
        cells = [actor.position.offset(dx * step, dy * step) for step in (1, 2)]
        score = 0.0
        for target in battle.effect_units_at_cells(cells):
            if target.unit_id in self.hit_this_owner_turn:
                continue
            damage = battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense"))
            if target.player_id == actor.player_id:
                score -= min(target.current_hp, damage) * 150.0
            elif battle.unit_can_be_selected(target, actor=actor)[0]:
                score += min(target.current_hp, damage) * 105.0
        visible_enemies = [unit for unit in battle.enemy_units(actor.player_id)
                           if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]
        score += 20.0 - 3.0 * min((battle.unit_distance_to_cell(unit, destination)
                                  for unit in visible_enemies), default=8)
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        ctx = battle.move_unit(
            actor, payload_position(payload), via_skill=True,
            straight_only=True, ignore_units=True,
            max_distance=3, exact_distance=3, tags={self.code},
        )
        if ctx.cancelled:
            return
        power = actor.stat("attack")
        for target in list(battle.effect_units_at_cells(ctx.path[1:-1])):
            if target is actor or not _present(target) or target.unit_id in self.hit_this_owner_turn:
                continue
            self.hit_this_owner_turn.add(target.unit_id)
            battle.queue_skill_effect_action(
                actor=actor, display_name="火焰飞越", effect_code="flame_flyover_hit",
                payload={"flame_flyover_target_id": target.unit_id,
                         "flame_flyover_power": power},
                target_units=[target], include_cell_units=False,
                hostile=target.player_id != actor.player_id,
                effect_resolver=_resolve_flame_flyover_hit,
            )


def _resolve_flame_aura(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("flame_aura_target_id") or ""))
    if not _present(actor) or not _present(target) or target is actor:
        return
    if battle.distance_between_units(actor, target) > 1:
        return
    battle.log_public_event(f"{actor.name} 的炎人周围灼烧影响 {target.name}。",
                            source=actor, target=target)
    battle.resolve_damage(DamageContext(
        source=actor, target=target, attack_power=4,
        is_skill=True, action_name="炎人周围灼烧", tags={"skill", "flame_hero_aura", "fire"},
    ))


class FlameHeroAuraTrait(Trait):
    def __init__(self) -> None:
        super().__init__("炎人周围灼烧", "每个英雄回合结束时，周围其他单位受到按攻4结算的伤害。")

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        owner = self.owner
        if not _present(owner):
            return
        for unit in list(battle.all_units()):
            if unit is owner or not _present(unit) or battle.distance_between_units(owner, unit) > 1:
                continue
            battle.queue_skill_effect_action(
                actor=owner, display_name="炎人周围灼烧", effect_code="flame_hero_aura",
                payload={"flame_aura_target_id": unit.unit_id},
                target_units=[unit], include_cell_units=False,
                hostile=unit.player_id != owner.player_id,
                effect_resolver=_resolve_flame_aura,
            )


class FlameHeroUltimateResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("对敌武将实伤重置大招", "每次真正伤害敌方武将，重置本人已用大招。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        owner = self.owner
        target = ctx.target
        if (owner is None or ctx.source is not owner or ctx.cancelled or ctx.actual_damage <= 0
                or target.player_id == owner.player_id or target.is_summon or target.is_clone):
            return
        reset = []
        for skill in owner.skills:
            if skill.is_ultimate and (skill.uses_this_turn or skill.uses_this_battle
                                      or skill.cooldown_remaining):
                skill.uses_this_turn = 0
                skill.uses_this_battle = 0
                skill.cooldown_remaining = 0
                reset.append(skill.name)
        if reset:
            battle.log_public_event(f"{owner.name} 伤害敌方武将，重置大招：{'、'.join(reset)}。",
                                    source=owner, target=target)
