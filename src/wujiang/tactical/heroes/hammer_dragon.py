"""R203 龙族三兄弟。锤星: area blows, dice smash and ancient-dragon roar."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    Battle, DamageContext, Position, QueuedAction, Skill, TargetContext, Trait, Unit,
)
from wujiang.tactical.heroes.ancient_dragon_family import StationaryDragonDiscount, ancient_dragon_origin
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.giant_dragon import DragonGuardStatus
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.red_dragon import RedDragonAreaAttack


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


def _smash_cells(battle: Battle, actor: Unit) -> list[Position]:
    body = set(battle.unit_cells(actor))
    return [cell for cell in square_around_cells(battle, body, 1) if cell not in body]


def _smash_targets(battle: Battle, actor: Unit, cells: list[Position]) -> list[Unit]:
    return [unit for unit in battle.effect_units_at_cells(cells) if unit.player_id != actor.player_id]


class HammerAreaAttack(RedDragonAreaAttack):
    """R203's two selected 2×2 basic attacks, using the existing area contract."""

    def __init__(self) -> None:
        super().__init__()
        self.name = "锤星双击"
        self.description = "每本人轮两次普通攻击；每次选与当前范相交的2×2区域，命中区域内的双方单位。"

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return max(value, 2)

    def basic_attack_area_affects_allies(self, battle: Battle, actor: Unit,
                                         payload: dict[str, Any] | None = None) -> bool:
        return True

    def basic_attack_payload_metadata(self, battle: Battle, actor: Unit,
                                      payload: dict[str, Any] | None = None) -> dict[str, Any]:
        metadata = super().basic_attack_payload_metadata(battle, actor, payload)
        metadata.pop("single_hit_per_recipient", None)
        return metadata

    def basic_attack_preview(self, battle: Battle, actor: Unit,
                             payload: dict[str, Any] | None = None) -> dict[str, Any]:
        preview = super().basic_attack_preview(battle, actor, payload)
        cells = list({Position(cell["x"], cell["y"])
                      for option in preview["pattern_destinations"] for cell in option["destination_cells"]})
        preview["target_unit_ids"] = [unit.unit_id for unit in battle.effect_units_at_cells(cells, ignore=actor)]
        return preview


class StationarySmashTrait(StationaryDragonDiscount):
    def __init__(self) -> None:
        super().__init__("原地重锤", "本人轮未移动时，DRSMASH可免费使用一次。使用此免费资格后，本轮不能普通移动。")


def _stationary_trait(actor: Unit) -> StationarySmashTrait | None:
    return next((trait for trait in actor.traits if isinstance(trait, StationarySmashTrait)), None)


def _smash_segment(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    if not _present(actor):
        return
    for target in _smash_targets(battle, actor, queued.target_cells):
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=actor.stat("attack"), is_skill=True,
            action_name="DRSMASH", tags={"skill", "drsmash", "dice_segment"},
            area_cell_hits=battle.unit_hit_count_for_cells(target, queued.target_cells),
        ))


class DragonSmashSkill(Skill):
    ai_payload_value_owned = True
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("drsmash", "DRSMASH",
                         "费1.5魔；每3本人轮免费一次，未移动的本人轮另免费一次；掷六面骰，外邻敌军各受骰子点数次伤害。",
                         mana_cost=1.5, target_mode="self")
        self.owner_turns_started = 0
        self.last_periodic_free_turn = -3

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        self.owner_turns_started += 1

    def _free_kind(self, battle: Battle, actor: Unit) -> str:
        stationary = _stationary_trait(actor)
        if stationary is not None and stationary.free_available(battle, actor):
            return "stationary"
        if self.owner_turns_started - self.last_periodic_free_turn >= 3:
            return "periodic"
        return ""

    def mana_cost_for_payload(self, battle: Battle, actor: Unit,
                              payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self._free_kind(battle, actor) else super().mana_cost_for_payload(battle, actor, payload)

    def prepay_resources(self, battle: Battle, actor: Unit, payload: dict[str, Any] | None = None) -> None:
        kind = self._free_kind(battle, actor)
        super().prepay_resources(battle, actor, payload)
        if kind == "stationary":
            stationary = _stationary_trait(actor)
            assert stationary is not None
            stationary.consume_free_use(battle)
        elif kind == "periodic":
            self.last_periodic_free_turn = self.owner_turns_started
        if kind:
            battle.log_public_event(f"{actor.name} 免费使用DRSMASH（{kind}）。", source=actor)

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return _smash_cells(battle, actor)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return _smash_targets(battle, actor, _smash_cells(battle, actor))

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"smash_cells": positions_to_dict(_smash_cells(battle, actor))}

    def directly_damages_on_use(self) -> bool:
        return True

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(_smash_cells(battle, actor)),
                "target_unit_ids": [unit.unit_id for unit in
                                    self.get_target_units_for_payload(battle, actor, {})],
                "secondary_cells": [], "requires_target": False,
                "free_use_available": bool(self._free_kind(battle, actor)),
                "mana_cost": self.mana_cost_for_payload(battle, actor, {})}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        cells = _smash_cells(battle, actor)
        attack = actor.stat("attack")
        half_pierce = any(getattr(component, "all_damage_half_pierce", False)
                          for component in actor.iter_components())
        score = 0.0
        for target in _smash_targets(battle, actor, cells):
            if target.magic_immunity:
                continue
            power = attack + battle.unit_hit_count_for_cells(target, cells) - 1
            defense = target.stat("defense")
            hit = battle.damage_rule.calculate_damage(power, defense)
            shielded_hit = battle.damage_rule.calculate_damage(power - 1, defense) if half_pierce else 0.0
            shields = target.total_shields()
            for face in range(1, 7):
                shielded = min(face, shields)
                damage = min(target.current_hp, hit * (face - shielded) + shielded_hit * shielded)
                if shields or damage > 0:
                    score += damage * 90.0 + 7.0
        if score <= 0:
            return -1000.0
        return score / 6.0 - self.mana_cost_for_payload(battle, actor, payload) * 14.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        if getattr(battle, "_ai_probe_active", False):
            rolled = 3
        else:
            rolled = battle.roll_die(6, action_name="DRSMASH六面骰",
                                     beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 的DRSMASH掷出 {rolled}。", source=actor)
        cells = battle.payload_positions(payload, "smash_cells")
        recipients = _smash_targets(battle, actor, cells)
        if not recipients:
            return
        for index in range(1, rolled + 1):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"DRSMASH第{index}击", effect_code="drsmash_segment",
                effect_resolver=_smash_segment,
                target_units=recipients, target_cells=cells, include_cell_units=False,
                payload={"refresh_cell_targets": "enemies",
                         "half_ignore_shield": bool(payload.get("half_ignore_shield"))},
                segment_index=index, segment_count=rolled,
            )


class HammerRoarStatus(DragonGuardStatus):
    half_pierce_damage_skills_only = True

    def __init__(self, *, self_cast: bool) -> None:
        super().__init__(self_cast=self_cast)
        self.name = "锤星龙吼"
        self.description = "守、速各+2；普攻与伤害技能半破魔，持续4本人轮。"
        self.defense_delta = 2
        self.speed_delta = 2
        self.duration = 5 if self_cast else 4

    def on_targeted(self, battle: Battle, ctx: TargetContext) -> None:
        if ctx.actor is self.owner and (ctx.damage_target or "attack" in ctx.tags):
            ctx.half_ignore_shield = True


class HammerDragonRoarSkill(Skill):
    is_ultimate = True
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    target_cells_are_geometry_only = True

    def __init__(self) -> None:
        super().__init__("hammer_dragon_roar", "龙吼",
                         "本场一次；周围5×5双方古龙武将及其召唤物守速各+2、普攻与伤害技能半破魔，持续4本人轮。",
                         max_uses_per_battle=1, target_mode="self")

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return square_around_cells(battle, battle.unit_cells(actor), 2)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        cells = battle.payload_positions(payload, "hammer_roar_cells") or self.get_target_cells_for_payload(battle, actor, payload)
        targets = [unit for unit in battle.effect_units_at_cells(cells, ignore=actor)
                   if ancient_dragon_origin(battle, unit)]
        if _present(actor) and set(battle.unit_cells(actor)).intersection(cells):
            targets.insert(0, actor)
        declared_ids = payload.get("hammer_roar_targets")
        if declared_ids is None:
            return targets
        original = set(declared_ids)
        return [target for target in targets if target.unit_id in original]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.get_target_cells_for_payload(battle, actor, payload)
        targets = self.get_target_units_for_payload(battle, actor, {})
        return {"hammer_roar_cells": positions_to_dict(cells),
                "hammer_roar_targets": [unit.unit_id for unit in targets]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.get_target_cells_for_payload(battle, actor, {})),
                "target_unit_ids": [unit.unit_id for unit in self.get_target_units_for_payload(battle, actor, {})],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = [unit for unit in self.get_target_units_for_payload(battle, actor, payload)
                   if not unit.has_status("锤星龙吼")]
        friends = [unit for unit in targets if unit.player_id == actor.player_id]
        enemies = [unit for unit in targets if unit.player_id != actor.player_id]
        nearby_enemy = any(_present(unit) and battle.distance_between_units(actor, unit) <= 4
                           for unit in battle.enemy_units(actor.player_id))
        own_value = 26.0 if nearby_enemy and actor in friends else 0.0
        return own_value + 48.0 * sum(unit is not actor for unit in friends) - 52.0 * len(enemies) - 14.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        for target in self.get_target_units_for_payload(battle, actor, payload):
            if target is not actor:
                ctx = battle.validate_target(actor, target, action_name=self.name, is_skill=True,
                                             is_hostile=target.player_id != actor.player_id,
                                             record_effect_on_validation=False)
                if ctx.cancelled:
                    continue
            old = target.get_status("锤星龙吼")
            if old is not None:
                target.remove_status(old, battle)
            target.add_status(HammerRoarStatus(self_cast=target is actor), source=actor)
            battle.record_skill_effect(target)
            battle.log_public_event(f"{target.name} 受到锤星龙吼，守速各+2并半破魔。",
                                    source=actor, target=target)
