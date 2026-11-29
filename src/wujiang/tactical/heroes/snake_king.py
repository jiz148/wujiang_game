"""R282 毒蛇王: persistent counters, local pressure, and global marsh weather."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import ActionError, Battle, BattleFieldEffect, Position, Skill, StatusEffect, Trait, Unit
from wujiang.tactical.heroes.common import payload_target_unit, positions_to_dict
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect


def snake_counters(unit: Unit) -> int:
    return sum(status.name == "毒蛇计数点" for status in unit.statuses)


def venom_counters(unit: Unit) -> int:
    return sum(status.name == "剧毒计数点" for status in unit.statuses)


def snake_named(unit: Unit) -> bool:
    return "毒蛇" in unit.name


def present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class SnakeCounterStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("毒蛇计数点", "长期保留；被蛇王及剧毒沼泽读取。", duration=None)


class VenomCounterStatus(StatusEffect):
    def __init__(self) -> None:
        super().__init__("剧毒计数点", "长期保留；与毒蛇计数点不同，剧毒沼泽可将其转化为回魔。", duration=None)


class SnakeDefenseAura(BattleFieldEffect):
    def __init__(self, source_unit_id: str) -> None:
        self.source_unit_id = source_unit_id
        super().__init__("毒蛇王守备压制", "周围7×7非毒蛇显示名单位按自身毒蛇点数降守，最低1。")

    def source(self, battle: Battle) -> Unit | None:
        owner = battle.units.get(self.source_unit_id)
        return owner if present(owner) and not owner.innate_traits_suppressed() else None

    def affected_cells(self, battle: Battle) -> list[Position]:
        owner = self.source(battle)
        if owner is None:
            return []
        return sorted({cell.offset(dx, dy) for cell in battle.unit_cells(owner)
                       for dx in range(-3, 4) for dy in range(-3, 4)
                       if battle.in_bounds(cell.offset(dx, dy))},
                      key=lambda cell: (cell.y, cell.x))

    def modify_unit_stat(self, battle: Battle, unit: Unit, stat_name: str, value: float) -> float:
        if stat_name != "defense" or not present(unit) or snake_named(unit):
            return value
        owner = self.source(battle)
        if owner is None or not set(battle.unit_cells(unit)).intersection(self.affected_cells(battle)):
            return value
        return max(1.0, value - snake_counters(unit))


class SnakeDefenseTrait(Trait):
    def __init__(self) -> None:
        super().__init__("毒蛇王守备压制", "周围7×7非毒蛇单位按自身毒蛇计数点降守，最低1，魔免无效。")

    def on_enter_battle(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None and not any(isinstance(effect, SnakeDefenseAura)
                                         and effect.source_unit_id == owner.unit_id
                                         for effect in battle.field_effects):
            battle.add_field_effect(SnakeDefenseAura(owner.unit_id))

    def on_owner_removed(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None:
            for effect in list(battle.field_effects):
                if isinstance(effect, SnakeDefenseAura) and effect.source_unit_id == owner.unit_id:
                    battle.remove_field_effect(effect)


class SnakeAttackCadence(Trait):
    def __init__(self) -> None:
        super().__init__("毒蛇点数连击", "本人普攻次数增加周围含自身单位的毒蛇计数点总数。")

    def modify_attack_actions_per_turn(self, value: int) -> int:
        owner = self.owner
        reference = getattr(owner, "_battle_ref", None)
        battle = reference() if reference is not None else None
        if owner is None or battle is None or not present(owner):
            return value
        radius = set(Position(x, y) for cell in battle.unit_cells(owner)
                     for x in range(cell.x - 1, cell.x + 2)
                     for y in range(cell.y - 1, cell.y + 2))
        return value + sum(snake_counters(unit) for unit in battle.all_units()
                           if present(unit) and any(cell in radius for cell in battle.unit_cells(unit)))


class SnakeFang(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("snake_fang", "毒蛇之牙",
                         "每本人轮一次；破魔，无即时伤害，给范内单位或本人放置1个长期毒蛇计数点。",
                         max_uses_per_turn=1, target_mode="unit")

    def targets(self, battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.all_units()
                if present(unit) and battle.unit_can_be_selected(unit, actor=actor)[0]
                and (unit is actor or battle.unit_target_in_range_and_line(
                    actor, unit, actor.targeting_range()))]

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if payload and payload.get("target_unit_id") is not None:
            try:
                if payload_target_unit(battle, payload) not in self.targets(battle, actor):
                    return False, "目标不在毒蛇之牙的合法范围内。"
            except ActionError as exc:
                return False, str(exc)
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        targets = self.targets(battle, actor)
        return {"cells": positions_to_dict([cell for unit in targets for cell in battle.unit_cells(unit)]),
                "target_unit_ids": [unit.unit_id for unit in targets],
                "secondary_cells": [], "requires_target": True}

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        target = payload_target_unit(battle, payload)
        return [target] if target in self.targets(battle, actor) else []

    def ignores_magic_immunity_for_payload(self, battle: Battle, actor: Unit,
                                           payload: dict[str, Any]) -> bool:
        return True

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
        try:
            target = payload_target_unit(battle, payload)
        except ActionError:
            return -1000.0
        if target not in self.targets(battle, actor):
            return -1000.0
        if target.player_id != actor.player_id and not snake_named(target):
            return 55.0 + 4.0 * min(4, snake_counters(target))
        return 23.0 if target is actor else 15.0 if target.player_id == actor.player_id else 5.0

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        target = payload_target_unit(battle, payload)
        if target not in self.targets(battle, actor):
            raise ActionError("毒蛇之牙目标已不合法。")
        target = battle.effect_recipient(target)
        ctx = battle.validate_target(actor, target, action_name=self.name,
                                     is_skill=True, is_hostile=target.player_id != actor.player_id,
                                     ignore_shield=True, ignore_magic_immunity=True,
                                     tags={"snake_counter", self.code})
        if ctx.cancelled:
            battle.log_public_event(ctx.reason, source=actor, target=target)
            return
        if target.player_id != actor.player_id and target.total_shields() > 0:
            target.consume_one_shield()
            battle.log_public_event(f"{target.name} 的1层护盾被毒蛇之牙破魔打掉。",
                                    source=actor, target=target)
        target.add_status(SnakeCounterStatus(), source=actor)
        battle.log_public_event(f"{target.name} 获得1个毒蛇计数点。", source=actor, target=target)


class PoisonMarsh(SimpleGlobalWeatherEffect):
    def __init__(self) -> None:
        super().__init__("剧毒沼泽", marker="沼")
        self.description = "非毒蛇显示名单位按毒蛇计数点降速；毒蛇名单位速+1、本人轮开局按剧毒计数点回魔。"

    def modify_unit_stat(self, battle: Battle, unit: Unit, stat_name: str, value: float) -> float:
        value = super().modify_unit_stat(battle, unit, stat_name, value)
        if stat_name != "speed" or not present(unit) or not battle.weather_effect_applies(self, unit):
            return value
        return value + 1 if snake_named(unit) else value - snake_counters(unit)

    def on_turn_start(self, battle: Battle, active_unit: Unit | None) -> None:
        if (present(active_unit) and snake_named(active_unit)
                and battle.weather_effect_applies(self, active_unit)):
            gained = active_unit.gain_mana(venom_counters(active_unit))
            if gained:
                battle.log_public_event(f"{active_unit.name} 从剧毒沼泽回复魔{gained:g}。",
                                        target=active_unit)


class PoisonMarshSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("poison_marsh", "剧毒沼泽", "大招：本场一次，把全场天气变为剧毒沼泽。",
                         max_uses_per_battle=1, target_mode="self")

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(battle.unit_cells(actor)),
                "target_unit_ids": [actor.unit_id], "secondary_cells": [],
                "requires_target": False}

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        if battle.has_weather("剧毒沼泽"):
            return -1000.0
        enemy_slow = sum(snake_counters(unit) for unit in battle.enemy_units(actor.player_id)
                         if present(unit) and not snake_named(unit))
        ally_slow = sum(snake_counters(unit) for unit in battle.player_units(actor.player_id)
                        if present(unit) and not snake_named(unit))
        snake_speed = sum(1 if unit.player_id == actor.player_id else -1
                          for unit in battle.all_units() if present(unit) and snake_named(unit))
        return 18.0 + (enemy_slow - ally_slow) * 12.0 + snake_speed * 6.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        battle.add_field_effect(PoisonMarsh(), source=actor)
        battle.log_public_event(f"{actor.name} 将全场天气改为剧毒沼泽。", source=actor)
