"""R202 Star Robin: square attacks, live challenge aura, and earned triple strikes."""

from __future__ import annotations

from contextlib import nullcontext
from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, Position,
    Skill, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.mechanics.directional_attack_area import queue_repeated_basic_attacks
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.prediction import direct_scoring


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class StarSquareAttackTrait(Trait):
    overrides_basic_attack_shape = True

    def __init__(self) -> None:
        super().__init__("星之方阵", "普攻在范内选择3×3区域，区域内每名敌军各受一次普通攻击。")

    def _patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        if actor.position is None:
            return []
        body = battle.unit_cells(actor)
        attack_range = actor.targeting_range()
        result: list[tuple[Position, list[Position]]] = []
        for y in range(battle.height - 2):
            for x in range(battle.width - 2):
                anchor = Position(x, y)
                if not any(origin.distance_to(anchor) <= attack_range
                           and battle.cells_are_straight_aligned(origin, anchor) for origin in body):
                    continue
                result.append((anchor, [Position(x + dx, y + dy)
                                        for dy in range(3) for dx in range(3)]))
        return result

    def _area(self, battle: Battle, actor: Unit,
              payload: dict[str, Any] | None) -> list[Position]:
        data = payload or {}
        if data.get("queued_resolution"):
            declared = battle.payload_positions(data, "attack_cells")
            if declared:
                return declared
        if data.get("reaction_attack") and not data.get("cells"):
            target = battle.units.get(str(data.get("target_unit_id") or ""))
            if target is not None:
                for _, area in self._patterns(battle, actor):
                    if set(area).intersection(battle.unit_cells(target)):
                        return area
        anchor = battle.payload_positions(data, "cells")
        if len(anchor) != 1:
            raise ActionError("星之罗宾的普攻须选择一片3×3区域的角格。")
        for choice, area in self._patterns(battle, actor):
            if choice == anchor[0]:
                return area
        raise ActionError("所选3×3普攻区域不在合法范围内。")

    def basic_attack_area_cells(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any] | None = None) -> list[Position] | None:
        return self._area(battle, actor, payload)

    def validate_declaration(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any]) -> None:
        self._area(battle, actor, payload)

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return False

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        if not payload or (not payload.get("cells") and not payload.get("reaction_attack")):
            return {}
        return {"attack_cells": positions_to_dict(self._area(battle, actor, payload)),
                "area_attack": True,
                "attack_name": "星之罗宾普攻"}

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
        patterns = self._patterns(battle, actor)
        anchors = [anchor for anchor, _ in patterns]
        targets = {unit.unit_id for _, area in patterns
                   for unit in battle.effect_units_at_cells(area, ignore=actor)
                   if unit.player_id != actor.player_id
                   and battle.unit_can_be_selected(unit, actor=actor)[0]}
        return {"cells": positions_to_dict(anchors), "target_unit_ids": sorted(targets),
                "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [{"pattern": [anchor.to_dict()],
                                           "destination_cells": positions_to_dict(area)}
                                          for anchor, area in patterns],
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 1,
                              "patterns": [[anchor.to_dict()] for anchor in anchors]}}

    def ai_basic_attack_variant_payload(self, battle: Battle, actor: Unit,
                                        snapshot: dict[str, Any]) -> dict[str, Any] | None:
        best: tuple[float, Position] | None = None
        attack = actor.stat("attack")
        for anchor, area in self._patterns(battle, actor):
            gain = sum(min(target.current_hp, battle.damage_rule.calculate_damage(
                attack + battle.unit_hit_count_for_cells(target, area) - 1, target.stat("defense")))
                for target in battle.effect_units_at_cells(area, ignore=actor)
                if target.player_id != actor.player_id and not target.physical_immunity
                and battle.unit_can_be_selected(target, actor=actor)[0])
            if gain > 0 and (best is None or gain > best[0]):
                best = gain, anchor
        if best is None:
            return None
        return {"type": "attack", "unit_id": actor.unit_id,
                "cells": [best[1].to_dict()]}


class StarChallengeAura(BattleFieldEffect):
    """Enforce Robin's live 13×13 challenge at formal declaration and impact."""

    def __init__(self, robin_id: str) -> None:
        super().__init__("星之挑战", "周围13×13内的敌军攻击与主动技能须影响星之罗宾。")
        self.robin_id = robin_id
        self.source_unit_id = robin_id

    def robin(self, battle: Battle) -> Unit | None:
        unit = battle.units.get(self.robin_id)
        return unit if _present(unit) and not unit.innate_traits_suppressed() else None

    def covers(self, battle: Battle, actor: Unit) -> bool:
        robin = self.robin(battle)
        return bool(robin is not None and _present(actor) and actor.player_id != robin.player_id
                    and any(abs(a.x - b.x) <= 6 and abs(a.y - b.y) <= 6
                            for a in battle.unit_cells(actor) for b in battle.unit_cells(robin)))

    def affected_cells(self, battle: Battle) -> list[Position]:
        robin = self.robin(battle)
        return square_around_cells(battle, battle.unit_cells(robin), 6) if robin is not None else []

    def _includes_robin(self, battle: Battle, actor: Unit, skill: Skill,
                        payload: dict[str, Any]) -> tuple[bool, bool]:
        robin = self.robin(battle)
        if robin is None:
            return False, False
        recipients = skill.get_target_units_for_payload(battle, actor, payload)
        if not recipients and payload.get("target_unit_id"):
            selected = battle.units.get(str(payload["target_unit_id"]))
            recipients = [selected] if selected is not None else []
        cells = skill.get_target_cells_for_payload(battle, actor, payload)
        affected = list(recipients)
        if cells:
            affected.extend(battle.effect_units_at_cells(cells, ignore=actor))
        includes = robin in affected or bool(set(cells).intersection(battle.unit_cells(robin)))
        has_other = (skill.moves_owner_on_use(battle, actor, payload)
                     or any(unit is not robin for unit in affected))
        return includes, has_other

    def can_attack_target_with_payload(self, battle: Battle, actor: Unit,
                                       target: Unit,
                                       payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        if not self.covers(battle, actor):
            return True, ""
        robin = self.robin(battle)
        if target is robin:
            return True, ""
        cells = battle.basic_attack_area_cells_for_payload(actor, payload) if payload else None
        if cells is not None and robin is not None and set(cells).intersection(battle.unit_cells(robin)):
            return True, ""
        return False, "星之挑战：区域普攻必须同时影响星之罗宾。"

    def blocks_skill_payload(self, battle: Battle, actor: Unit, skill: Skill,
                             payload: dict[str, Any] | None) -> tuple[bool, str]:
        if not skill.is_active or not self.covers(battle, actor):
            return False, ""
        if not payload and skill.target_mode != "self":
            return False, ""
        try:
            if payload and not skill.effective_skill_for_payload(battle, actor, payload).is_active:
                return False, ""
            includes, has_other = self._includes_robin(battle, actor, skill, payload or {})
        except (ActionError, KeyError, TypeError, ValueError):
            return False, ""  # Incomplete previews are checked at declaration.
        if skill.target_mode == "self" and not includes:
            return True, "星之挑战：不能对罗宾以外的单位使用主动技能。"
        if has_other and not includes:
            return True, "星之挑战：主动技能影响其他单位时必须同时影响星之罗宾。"
        return False, ""

    def ai_requires_skill_candidate_legality(self, battle: Battle, actor: Unit,
                                             skill: Skill) -> bool:
        return skill.is_active and self.covers(battle, actor)

    def _impact_allowed(self, battle: Battle, source: Unit | None,
                        target: Unit, is_skill: bool) -> bool:
        if source is None or not self.covers(battle, source):
            return True
        robin = self.robin(battle)
        if target is robin:
            return True
        action = battle.resolving_action
        from_skill = is_skill or (action is not None and action.action_type == "skill")
        if from_skill and not battle.resolving_active_skill_from(source):
            return True
        if action is not None and (action.actor_id == source.unit_id or from_skill):
            cells = action.target_cells or battle.payload_positions(action.payload, "attack_cells")
            if robin is not None and set(cells).intersection(battle.unit_cells(robin)):
                return True
            if robin is not None and robin.unit_id in action.target_unit_ids:
                return True
        return False

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if (not ctx.cancelled and not ctx.from_field_effect
                and (ctx.is_skill or "attack" in ctx.tags)
                and not self._impact_allowed(battle, ctx.actor, ctx.target, ctx.is_skill)):
            ctx.cancelled = True
            ctx.reason = "星之挑战阻止此次动作影响罗宾以外的目标。"

    def on_before_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if (not ctx.cancelled and not ctx.from_field_effect
                and (ctx.is_skill or "attack" in ctx.tags)
                and not self._impact_allowed(battle, ctx.source, ctx.target, ctx.is_skill)):
            ctx.cancelled = True
            ctx.reason = "星之挑战阻止此次动作影响罗宾以外的目标。"


class StarChallengeTrait(Trait):
    def __init__(self) -> None:
        super().__init__("星之挑战", "周围13×13内敌军的攻击与主动技能若影响其他单位，必须同时影响本将。")
        self.field: StarChallengeAura | None = None

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is None or self.field in battle.field_effects:
            return
        self.field = StarChallengeAura(self.owner.unit_id)
        battle.add_field_effect(self.field, source=self.owner)

    def on_owner_removed(self, battle: Battle) -> None:
        if self.field in battle.field_effects:
            battle.remove_field_effect(self.field)
        self.field = None


class StarDefenseGrowthTrait(Trait):
    def __init__(self) -> None:
        super().__init__("星之守备", "周围13×13每有一名敌方单位破坏，本将守永久+1。")
        self.growth = 0

    def modify_stat(self, stat_name: str, value: float) -> float:
        return value + self.growth if stat_name == "defense" else value

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if (not _present(owner) or direct_scoring() or getattr(battle, "_ai_probe_active", False)
                or destroyed_unit.player_id == owner.player_id
                or not destroyed_unit.last_destroyed_cells):
            return
        if set(destroyed_unit.last_destroyed_cells).intersection(
                square_around_cells(battle, battle.unit_cells(owner), 6)):
            self.growth += 1
            battle.log_public_event(f"{owner.name} 周围敌军破坏，守+1。",
                                    source=owner, target=destroyed_unit)


class StarJudgementSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("star_judgement", "星的制裁",
                         "大招：选择当前普攻可选的3×3区域，连续攻击3次；受敌伤或成功保护后重置。",
                         max_uses_per_battle=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[tuple[Position, list[Position]]]:
        attack = next((trait for trait in actor.traits if isinstance(trait, StarSquareAttackTrait)), None)
        return attack._patterns(battle, actor) if attack is not None else []

    def chosen_cells(self, battle: Battle, actor: Unit,
                     payload: dict[str, Any]) -> list[Position]:
        declared = battle.payload_positions(payload, "declared_star_judgement_cells")
        if declared:
            return declared
        chosen = battle.payload_positions(payload, "cells")
        if not chosen and payload.get("x") is not None and payload.get("y") is not None:
            chosen = [Position(int(payload["x"]), int(payload["y"]))]
        if len(chosen) == 1:
            for anchor, area in self.patterns(battle, actor):
                if anchor == chosen[0]:
                    return area
        raise ActionError("请选择当前普攻可选的一片3×3区域。")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        patterns = self.patterns(battle, actor)
        anchors = [anchor for anchor, _ in patterns]
        return {"cells": positions_to_dict(anchors), "target_unit_ids": [],
                "secondary_cells": [], "requires_target": True,
                "pattern_destinations": [
                    {"pattern": [anchor.to_dict()], "destination_cells": positions_to_dict(area)}
                    for anchor, area in patterns],
                "selection": {"mode": "pattern_cells", "ordered": False,
                              "required_cells": 1,
                              "patterns": [[anchor.to_dict()] for anchor in anchors]}}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"declared_star_judgement_cells": positions_to_dict(
            self.chosen_cells(battle, actor, payload))}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": [anchor.to_dict()]} for anchor, _ in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        from wujiang.tactical.rooms.ai_damage_probes import probe_attack_damage_impact
        from wujiang.tactical.rooms.ai_probe import ai_probe_rollback

        try:
            cells = self.chosen_cells(battle, actor, payload)
            targets = battle.effect_units_at_cells(cells, ignore=actor)
        except (ActionError, KeyError, TypeError, ValueError):
            return -1000.0
        value = -22.0
        enemy_gain = False
        attack = actor.stat("attack")
        attack_payload = {"queued_resolution": True, "reaction_attack": True,
                          "attack_cells": positions_to_dict(cells), "area_attack": True,
                          "attack_tags": ["area_attack", self.code]}
        for target in targets:
            if target.physical_immunity:
                continue
            covered_cells = battle.unit_hit_count_for_cells(target, cells)
            shields = target.total_shields()
            hits = max(0, 3 - shields)
            damage = 0.0
            if hits:
                # Shielded strikes can clear charges without removing other damage defenses.
                with ai_probe_rollback(battle) if shields else nullcontext():
                    for _ in range(shields):
                        target.consume_one_shield()
                    damage = probe_attack_damage_impact(battle, actor, target, attack_payload,
                                                        attack_power=attack, area_cell_hits=covered_cells).damage
            impact = min(target.current_hp, damage * hits) * 140.0 + min(3, shields) * 12.0
            value += impact if target.player_id != actor.player_id else -1.5 * impact
            enemy_gain |= target.player_id != actor.player_id and impact > 0
        return value if enemy_gain and value > 0 else -1000.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        queue_repeated_basic_attacks(battle, actor,
                                     cells=self.chosen_cells(battle, actor, payload),
                                     count=3, name=self.name, code=self.code, count_covered_cells=True)


class StarJudgementResetTrait(Trait):
    def __init__(self) -> None:
        super().__init__("星的制裁重置", "每次受敌方真实血伤或保护成功时，重置星的制裁。")

    def _reset(self, battle: Battle, source: Unit | None) -> None:
        owner = self.owner
        if not _present(owner) or source is None or source.player_id == owner.player_id:
            return
        skill = owner.skill_map().get("star_judgement")
        if skill is None or skill.uses_this_battle == 0 or direct_scoring() or getattr(battle, "_ai_probe_active", False):
            return
        skill.uses_this_battle = 0
        skill.cooldown_remaining = 0
        battle.log_public_event(f"{owner.name} 抵住敌方攻势，重置【星的制裁】。", source=owner)

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        if ctx.target is self.owner and ctx.actual_damage > 0:
            self._reset(battle, ctx.source)

    def on_damage_cancelled(self, battle: Battle, ctx: DamageContext) -> None:
        if (ctx.target is self.owner
                and "protection_shield_blocked_damage" in ctx.modifier_receipts):
            self._reset(battle, ctx.source)
