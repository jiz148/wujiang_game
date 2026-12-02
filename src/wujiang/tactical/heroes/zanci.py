"""R178 六武冢。斩次: delayed ambush, purple-flame stasis and blocked-hit recoil."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position, QueuedAction,
    Skill, StatusEffect, Trait, Unit,
)
from wujiang.tactical.heroes.ai_policy import HeroAIPolicy
from wujiang.tactical.heroes.common import (
    match_payload_pattern, pattern_selection_preview, positions_to_dict,
)
from wujiang.tactical.heroes.mechanics.clan_guard import ClanGuardTraitBase, clan_neighbors
from wujiang.tactical.heroes.mechanics.electric_wind import front_rectangle_patterns
from wujiang.tactical.heroes.mechanics.racial_weather import RacialWeatherEffect


def _present(unit: Unit | None) -> bool:
    return unit is not None and unit.alive and not unit.banished and unit.position is not None


def _ambush_landings(battle: Battle, actor: Unit, target: Unit) -> list[Position]:
    footprint = battle.unit_cells(target)
    body = set(footprint)
    candidates = dict.fromkeys(cell for occupied in footprint
                              for cell in battle.neighbors(occupied) if cell not in body)
    return [cell for cell in candidates if battle.can_place_unit(actor, cell, ignore=actor, mover=actor)]


class ZanciAmbushDefense(StatusEffect):
    def __init__(self) -> None:
        super().__init__("六武冢奇袭守备", "本次奇袭所在本人轮守+2。",
                         duration=1, tick_scope="owner_turn_end")

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + 2 if stat_name == "defense" else value


class ZanciAmbushPending(StatusEffect):
    ai_optional_choice_owned = True
    requires_damage_choice = True

    def __init__(self, target_id: str) -> None:
        super().__init__("六武冢奇袭预告", "下个本人轮开始瞬移到指定敌人周围并攻击一周。")
        self.target_id = target_id

    def landings(self, battle: Battle) -> list[Position]:
        owner = self.owner
        target = battle.units.get(self.target_id)
        if not _present(owner) or not _present(target) or target.player_id == owner.player_id:
            return []
        return _ambush_landings(battle, owner, target)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or prompt.get("kind") != "required_placement"
                or (prompt.get("choice_context") or {}).get("zanci_ambush") != actor.unit_id):
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (TypeError, ValueError):
            return -1000.0
        cell = Position(x, y)
        if cell not in self.landings(battle):
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        count = sum(any(body.distance_to(cell) <= 1 for body in battle.unit_cells(unit))
                    for unit in enemies)
        return count * 90.0 - sum(unit.stat("attack") for unit in enemies
                                   if battle.unit_distance_to_cell(unit, cell) <= unit.targeting_range()) * 3.0

    @staticmethod
    def _resolve_attack(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
        recipients = [battle.units[unit_id] for unit_id in queued.target_unit_ids
                      if unit_id in battle.units]
        attack_cells = set(queued.target_cells)
        contexts: list[DamageContext] = []
        for unit in recipients:
            if (not _present(unit) or unit.player_id == actor.player_id
                    or attack_cells.isdisjoint(battle.unit_cells(unit))):
                continue
            ctx = battle.resolve_attack_damage(actor, unit, action_name="六武冢的奇袭·环击",
                                               tags={"zanci_ambush", "area_attack"},
                                               payload={"area_attack": True,
                                                        "single_hit_per_recipient": True})
            if ctx is not None:
                contexts.append(ctx)
        actor.notify_basic_attack_finished(battle, {"area_attack": True, "zanci_ambush": True},
                                           contexts, missed=not contexts)

    def on_owner_turn_start(self, battle: Battle) -> None:
        owner = self.owner
        if not _present(owner):
            return
        landings = self.landings(battle)
        if not landings:
            owner.remove_status(self, battle)
            battle.log_public_event(f"{owner.name} 的六武冢奇袭没有可用锚点或落格。", source=owner)
            return
        choices = [f"{cell.x},{cell.y}" for cell in landings]
        choice = battle.optional_position_choice(
            owner, choices, action_name="六武冢奇袭：选择敌人周围落格", kind="required_placement",
            choice_context={"zanci_ambush": owner.unit_id, "target_unit_id": self.target_id,
                            "placement_cells": positions_to_dict(landings)},
        )
        if choice not in choices:
            return
        landing = landings[choices.index(choice)]
        owner.remove_status(self, battle)
        try:
            moved = battle.move_unit(owner, landing, via_skill=True, allow_anywhere=True,
                                     tags={"zanci_ambush"})
        except ActionError:
            return
        if moved.cancelled or owner.position != landing:
            return
        owner.add_status(ZanciAmbushDefense(), source=owner)
        cells = battle.neighbors(owner.position)
        recipients = [unit for unit in battle.enemy_units(owner.player_id)
                      if _present(unit) and any(cell in battle.unit_cells(unit) for cell in cells)]
        payload: dict[str, Any] = {"origin_action_type": "attack"}
        clan = next((component for component in owner.iter_components()
                     if isinstance(component, ZanciClanTrait)), None)
        if clan is not None:
            piercing = []
            for unit in recipients:
                target = battle.effect_recipient(unit)
                if clan.piercing_basic_attack_followup_applies(battle, owner, target):
                    piercing.append(target.unit_id)
            if piercing:
                payload["piercing_target_unit_ids"] = piercing
        battle.queue_skill_effect_action(
            actor=owner, display_name="六武冢的奇袭·环击", effect_code="zanci_ambush_attack",
            target_units=recipients, target_cells=cells, include_cell_units=False,
            payload=payload, effect_resolver=self._resolve_attack,
        )
        battle.log_public_event(f"{owner.name} 瞬移奇袭，当前本人轮守+2。", source=owner)


class ZanciAmbushSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    requires_direct_unit_target_line = False

    def __init__(self) -> None:
        super().__init__("zanci_ambush", "六武冢的奇袭",
                         "每3本人轮一次；锁定敌人，下次本人轮开始移至其周围、环击并守+2。",
                         cooldown_turns=3, target_mode="enemy")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.enemy_units(actor.player_id)
                if _present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.targets(battle, actor):
            return False, "没有可预告的敌方目标。"
        if payload and payload.get("target_unit_id"):
            if payload["target_unit_id"] not in {unit.unit_id for unit in self.targets(battle, actor)}:
                return False, "奇袭目标不可选择。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets
                                             for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        unit = battle.units.get(str(payload.get("target_unit_id") or ""))
        return [unit] if unit in self.targets(battle, actor) else []

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "target_unit_id": unit.unit_id} for unit in self.targets(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            return -1000.0
        target = targets[0]
        if not _ambush_landings(battle, actor, target):
            return -1000.0
        return 55.0 + min(target.current_hp, actor.stat("attack")) * 12.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = self.get_target_units_for_payload(battle, actor, payload)
        if not targets:
            raise ActionError("奇袭目标不再合法。")
        old = actor.get_status("六武冢奇袭预告")
        if old is not None:
            actor.remove_status(old, battle)
        actor.add_status(ZanciAmbushPending(targets[0].unit_id), source=actor)


class ZanciTimeStopField(BattleFieldEffect):
    def __init__(self, source_id: str, source_player_id: int,
                 cells: list[Position], created_turn: int) -> None:
        super().__init__("六武冢的时停", "敌方非魔免单位在区内禁移动/主动技能；己方六武冢速+3。")
        self.source_unit_id = source_id
        self.source_player_id = source_player_id
        self.cells = tuple(cells)
        self.created_turn = created_turn
        self.remaining_owner_turns = 5

    def affected_cells(self, battle: Battle) -> list[Position]:
        return list(self.cells)

    def board_marker(self, battle: Battle) -> str:
        return "停"

    def inside(self, battle: Battle, unit: Unit, position: Position | None = None) -> bool:
        at = unit.position if position is None else position
        return at is not None and any(cell in self.cells for cell in battle.unit_cells_at(unit, at))

    def frozen(self, battle: Battle, unit: Unit) -> bool:
        return (unit.player_id != self.source_player_id and _present(unit)
                and not unit.magic_immunity and not unit.direct_effects_blocked()
                and self.inside(battle, unit))

    def allows_unit_position(self, battle: Battle, unit: Unit, position: Position) -> bool:
        return not self.frozen(battle, unit) or position == unit.position

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        if skill.timing == "active" and self.frozen(battle, actor):
            return True, "六武冢时停区域内不能使用主动技能。"
        return False, ""

    def modify_unit_stat(self, battle: Battle, unit: Unit,
                         stat_name: str, value: float) -> float:
        if (stat_name == "speed" and unit.player_id == self.source_player_id
                and "六武冢" in unit.name and self.inside(battle, unit)):
            return value + 3
        return value

    def on_any_turn_end(self, battle: Battle, ended_player_id: int) -> None:
        source = battle.units.get(self.source_unit_id)
        if not _present(source):
            battle.remove_field_effect(self)
        elif (battle.unit_belongs_to_current_turn(source)
              and battle.turn_number >= self.created_turn):
            self.remaining_owner_turns -= 1
            if self.remaining_owner_turns <= 0:
                battle.remove_field_effect(self)


class ZanciTimeStopSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("zanci_time_stop", "六武冢的时停",
                         "仅紫炎的霞城中使用；身前宽3至棋盘边缘，持续5本人轮。",
                         max_uses_per_battle=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return front_rectangle_patterns(battle, actor, max(battle.width, battle.height), 3)

    def chosen(self, battle: Battle, actor: Unit,
               payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not battle.unit_in_weather("紫炎的霞城", actor):
            return False, "仅能在紫炎的霞城中使用。"
        if payload and "cells" in payload:
            try:
                self.chosen(battle, actor, payload)
            except (ActionError, KeyError, TypeError, ValueError):
                return False, "请选择合法的身前时停区域。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        preview = pattern_selection_preview(self.patterns(battle, actor))
        preview_cells = {(point["x"], point["y"]) for point in preview["cells"]}
        preview.update(target_unit_ids=[unit.unit_id for unit in battle.all_units()
                                        if (unit.player_id == actor.player_id
                                            or battle.unit_can_be_selected(unit, actor=actor)[0])
                                        and any((cell.x, cell.y) in preview_cells
                                                for cell in battle.unit_cells(unit))],
                       secondary_cells=[], requires_target=True)
        return preview

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen(battle, actor, payload)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        ranked = sorted(self.patterns(battle, actor),
                        key=lambda cells: self.ai_payload_value(
                            battle, actor, {"cells": positions_to_dict(cells)}), reverse=True)
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in ranked[:4]]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        if not battle.unit_in_weather("紫炎的霞城", actor):
            return -1000.0
        try:
            cells = self.chosen(battle, actor, payload)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        units = [unit for unit in battle.effect_units_at_cells(cells)
                 if unit.player_id == actor.player_id
                 or battle.unit_can_be_selected(unit, actor=actor)[0]]
        enemy_value = sum(90.0 + unit.level * 8.0 for unit in units
                          if unit.player_id != actor.player_id and not unit.magic_immunity)
        ally_value = sum(24.0 for unit in units
                         if unit.player_id == actor.player_id and "六武冢" in unit.name)
        return enemy_value + ally_value - 40.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = self.chosen(battle, actor, payload)
        battle.add_field_effect(ZanciTimeStopField(actor.unit_id, actor.player_id,
                                                   cells, battle.turn_number), source=actor)
        battle.log_public_event(f"{actor.name} 在身前开启六武冢的时停。", source=actor)


class ZanciBlockedRecoilTrait(Trait):
    def __init__(self) -> None:
        super().__init__("斩次挡击反推", "挡住本人普攻后被推离2格并禁攻及主动技能到下次本人轮结束。")

    def on_basic_attack_finished(self, battle: Battle, actor: Unit,
                                 payload: dict[str, Any], damage_contexts: list[DamageContext],
                                 missed: bool) -> None:
        if actor is not self.owner or payload.get("basic_attack_cancelled"):
            return
        for ctx in damage_contexts:
            target = ctx.target
            if (ctx.source is not actor or ctx.is_skill or "shield_blocked_damage" not in ctx.modifier_receipts
                    or not _present(target)):
                continue
            dx = (target.position.x > actor.position.x) - (target.position.x < actor.position.x)
            dy = (target.position.y > actor.position.y) - (target.position.y < actor.position.y)
            if dx or dy:
                for steps in (2, 1):
                    landing = target.position.offset(dx * steps, dy * steps)
                    if not battle.in_bounds(landing):
                        continue
                    try:
                        result = battle.move_unit(target, landing, forced=True, straight_only=True,
                                                  max_distance=steps, tags={"zanci_recoil"})
                    except ActionError:
                        continue
                    if not result.cancelled:
                        break
            target.add_status(ZanciBlockedAttackSeal(), source=actor)
            battle.log_public_event(f"{target.name} 挡住 {actor.name} 的普攻，被反推并封住攻技。",
                                    source=actor, target=target)


class ZanciBlockedAttackSeal(StatusEffect):
    def __init__(self) -> None:
        super().__init__("斩次挡击封攻", "至下个本人轮结束前不能普攻或使用主动技能。",
                         duration=1, tick_scope="owner_turn_end")

    def can_use_basic_attack(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> tuple[bool, str]:
        return False, "挡击后暂时不能普攻。"

    def blocks_skill_use(self, battle: Battle, actor: Unit, skill: Skill) -> tuple[bool, str]:
        return (True, "挡击后暂时不能用主动技能。") if skill.timing == "active" else (False, "")


class ZanciClanTrait(ClanGuardTraitBase):
    def __init__(self) -> None:
        super().__init__("斩次六武冢", "紫炎中普攻半破魔；附近同族使速+1并可代受致命伤。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = ref() if callable(ref) else None
        return (value + 1 if stat_name == "speed" and battle is not None
                and owner is not None and clan_neighbors(battle, owner) else value)

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.source is self.owner and not ctx.is_skill and "attack" in ctx.tags
                and battle.unit_in_weather("紫炎的霞城", self.owner)):
            ctx.half_ignore_shield = True

    def piercing_basic_attack_followup_applies(self, battle: Battle, actor: Unit, target: Unit) -> bool:
        return (actor is self.owner and battle.unit_in_weather("紫炎的霞城", actor)
                and not any(isinstance(effect, RacialWeatherEffect) and effect.protects_piercing(
                    battle, target, is_skill=False, tags={"attack"}, ignore_shield=False,
                    half_ignore_shield=True, from_field_effect=False) for effect in battle.field_effects))


class ZanciAIPolicy(HeroAIPolicy):
    def early_attack_score(self, battle: Battle, actor: Unit, target: Unit | None,
                           payload: dict, profile: Any, shared: Any) -> float | None:
        if payload.get("choice_code"):
            return shared.r23_attack_value(battle, actor, payload)
        return None

    def skill_score_bonus(self, battle: Battle, actor: Unit, action: dict,
                          payload: dict, score: float) -> float:
        if payload.get("skill_code") != "pierce":
            return 0.0
        free = actor.skill_map().get("chess_synergy_pierce")
        if free is not None and free.can_use(battle, actor, {**payload, "skill_code": free.code})[0]:
            return -1e-6
        return 0.0

