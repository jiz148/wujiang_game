"""R203 龙族三兄弟。锤星: area blows, dice smash and ancient-dragon roar."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    Battle, DamageContext, Position, QueuedAction, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.ancient_dragon_family import ancient_dragon_targets as _roar_targets
from wujiang.tactical.heroes.common import positions_to_dict
from wujiang.tactical.heroes.giant_dragon import DragonGuardStatus
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.red_dragon import RedDragonAreaAttack


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and unit.position is not None and not unit.banished)


def _smash_cells(battle: Battle, actor: Unit) -> list[Position]:
    body = set(battle.unit_cells(actor))
    return [cell for cell in square_around_cells(battle, body, 1) if cell not in body]


class HammerAreaAttack(RedDragonAreaAttack):
    """R203's two selected 2×2 basic attacks, using the existing area contract."""

    def __init__(self) -> None:
        super().__init__()
        self.name = "锤星双击"
        self.description = "每本人轮两次普通攻击；每次选与范1相交的2×2区域。"

    def modify_attack_actions_per_turn(self, value: int) -> int:
        return max(value, 2)


class StationarySmashTrait(Trait):
    """One separate no-move free cast per hero turn."""

    def __init__(self) -> None:
        super().__init__("原地重锤", "当前本人回合未移动时，DRSMASH可免费使用一次。")
        self.free_used_turn = -1

    def free_available(self, battle: Battle, actor: Unit) -> bool:
        return (actor is self.owner and not actor.moved_this_turn
                and self.free_used_turn != battle.turn_number)

    def consume_free_use(self, battle: Battle) -> None:
        self.free_used_turn = battle.turn_number


def _stationary_trait(actor: Unit) -> StationarySmashTrait | None:
    return next((trait for trait in actor.traits if isinstance(trait, StationarySmashTrait)), None)


def _smash_segment(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    if not _present(actor):
        return
    power = float(queued.payload.get("declared_attack_power", actor.stat("attack")))
    for target_id in queued.target_unit_ids:
        target = battle.units.get(target_id)
        if (not _present(target) or target.player_id == actor.player_id
                or not any(cell in queued.target_cells for cell in battle.unit_cells(target))):
            continue
        battle.resolve_damage(DamageContext(
            source=actor, target=target, attack_power=power, is_skill=True,
            action_name="DRSMASH", tags={"skill", "drsmash", "dice_segment"},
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
        return [unit for unit in battle.effect_units_at_cells(_smash_cells(battle, actor), ignore=actor)
                if unit.player_id != actor.player_id and _present(unit)]

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"smash_target_ids": [unit.unit_id for unit in
                                     self.get_target_units_for_payload(battle, actor, payload)],
                "smash_cells": positions_to_dict(_smash_cells(battle, actor)),
                "declared_attack_power": actor.stat("attack")}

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
        targets = self.get_target_units_for_payload(battle, actor, payload)
        damage = sum(min(target.current_hp, battle.damage_rule.calculate_damage(
            actor.stat("attack"), target.stat("defense")))
                     for target in targets if not target.magic_immunity)
        if damage <= 0 and not any(target.total_shields() for target in targets):
            return -1000.0
        score = damage * 3.5 * 90.0 + len(targets) * 7.0
        return score - self.mana_cost_for_payload(battle, actor, payload) * 14.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        targets = [battle.units.get(unit_id) for unit_id in payload.get("smash_target_ids", [])]
        recipients = [unit for unit in targets if _present(unit) and unit.player_id != actor.player_id]
        if getattr(battle, "_ai_probe_active", False):
            rolled = 3
        else:
            rolled = battle.roll_die(6, action_name="DRSMASH六面骰",
                                     beneficiary_player_id=actor.player_id)
        battle.log_public_event(f"{actor.name} 的DRSMASH掷出 {rolled}。", source=actor)
        if not recipients:
            return
        cells = battle.payload_positions(payload, "smash_cells")
        for index in range(1, rolled + 1):
            battle.queue_skill_effect_action(
                actor=actor, display_name=f"DRSMASH第{index}击", effect_code="drsmash_segment",
                effect_resolver=_smash_segment,
                target_units=recipients, target_cells=cells, include_cell_units=False,
                payload={"declared_attack_power": payload.get("declared_attack_power", actor.stat("attack"))},
                segment_index=index, segment_count=rolled,
            )


class HammerRoarStatus(DragonGuardStatus):
    def __init__(self, *, self_cast: bool) -> None:
        super().__init__(self_cast=self_cast)
        self.name = "锤星龙吼"
        self.description = "守、速各+2；普攻与伤害技能半破魔，持续4本人轮。"
        self.defense_delta = 2
        self.speed_delta = 2
        self.duration = 5 if self_cast else 4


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
        return _roar_targets(battle, actor)

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        return {"hammer_roar_target_ids": [unit.unit_id for unit in _roar_targets(battle, actor)]}

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.get_target_cells_for_payload(battle, actor, {})),
                "target_unit_ids": [unit.unit_id for unit in _roar_targets(battle, actor)],
                "secondary_cells": [], "requires_target": False}

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        targets = [unit for unit in _roar_targets(battle, actor) if not unit.has_status("锤星龙吼")]
        friends = [unit for unit in targets if unit.player_id == actor.player_id]
        enemies = [unit for unit in targets if unit.player_id != actor.player_id]
        nearby_enemy = any(_present(unit) and battle.distance_between_units(actor, unit) <= 4
                           for unit in battle.enemy_units(actor.player_id))
        own_value = 26.0 if nearby_enemy and actor in friends else 0.0
        return own_value + 48.0 * sum(unit is not actor for unit in friends) - 52.0 * len(enemies) - 14.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        declared = set(payload.get("hammer_roar_target_ids") or
                       [unit.unit_id for unit in _roar_targets(battle, actor)])
        for target in _roar_targets(battle, actor):
            if target.unit_id not in declared:
                continue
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
