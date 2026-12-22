"""R275 海龙。创造者: additive rain/sea weather and chainable sea attacks."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, DamageContext, HeroUnit, MoveContext, Position,
    QueuedAction, Skill, Trait, Unit,
)
from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
from wujiang.tactical.heroes.mechanics.next_five_geometry import square_around_cells
from wujiang.tactical.heroes.mechanics.racial_weather import SimpleGlobalWeatherEffect
from wujiang.tactical.heroes.mechanics.water_weather import _hero_family_attribute
from wujiang.tactical.heroes.water_mage import WaterMageWaveSkill


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


def _resolve_sea_hit(battle: Battle, actor: Unit, queued: QueuedAction) -> None:
    target = battle.units.get(str(queued.payload.get("target_unit_id") or ""))
    if not _present(target):
        return
    battle.resolve_damage(DamageContext(
        source=actor, target=target,
        attack_power=float(queued.payload["attack_power"]), is_skill=True,
        action_name=str(queued.payload["action_name"]),
        tags={"skill", str(queued.payload["effect_code"])},
    ))


def _queue_sea_hit(battle: Battle, actor: Unit, target: Unit, *,
                   code: str, name: str, after_death: bool = False) -> None:
    battle.queue_skill_effect_action(
        actor=actor, display_name=name, effect_code=code,
        payload={"target_unit_id": target.unit_id, "attack_power": actor.stat("attack"),
                 "action_name": name, "after_death_effect": after_death},
        target_units=[target], target_cells=battle.unit_cells(target),
        include_cell_units=False, hostile=target.player_id != actor.player_id,
        effect_resolver=_resolve_sea_hit,
    )


class SeaDragonRainField(SimpleGlobalWeatherEffect):
    """Rain exists only while its owning dragon has an unsuppressed trait."""

    mergeable_weather = False

    def __init__(self, source: Unit) -> None:
        super().__init__("暴雨", marker="雨")
        self.source_unit_id = source.unit_id

    def merge_into_existing(self, battle: Battle, existing_effects: list) -> bool:
        return any(isinstance(effect, SeaDragonRainField)
                   and effect.source_unit_id == self.source_unit_id for effect in existing_effects)

    def weather_is_active(self, battle: Battle) -> bool:
        source = battle.units.get(self.source_unit_id)
        return bool(_present(source) and not source.innate_traits_suppressed())


class SeaDragonRainTrait(Trait):
    def __init__(self) -> None:
        super().__init__("古龙暴雨", "在场时添加全场暴雨；离场或特性无效时停止。")

    def on_enter_battle(self, battle: Battle) -> None:
        if self.owner is not None:
            battle.add_field_effect(SeaDragonRainField(self.owner), source=self.owner)

    def _remove(self, battle: Battle) -> None:
        owner = self.owner
        if owner is not None:
            for effect in list(battle.field_effects):
                if (isinstance(effect, SeaDragonRainField)
                        and effect.source_unit_id == owner.unit_id):
                    battle.remove_field_effect(effect)

    def on_owner_banished(self, battle: Battle) -> None:
        self._remove(battle)

    def on_owner_restored(self, battle: Battle) -> None:
        self.on_enter_battle(battle)

    def on_owner_removed(self, battle: Battle) -> None:
        self._remove(battle)


class DeepSeaJewelSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("deep_sea_jewel", "深海宝玉",
                         "费1魔、每本人轮一次；添加持续3轮的全场大海，不覆盖其他天气。",
                         mana_cost=1, max_uses_per_turn=1, target_mode="self")

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        sea = [effect for effect in battle.field_effects
               if getattr(effect, "global_weather", False)
               and getattr(effect, "weather_name", "") == "大海"
               and effect.weather_is_active(battle)]
        if sea and any(effect.duration is None or effect.duration > 1 for effect in sea):
            return -100.0
        value = 45.0 if not battle.unit_in_weather("大海", actor) else 4.0
        for unit in battle.all_units():
            if not _present(unit) or battle.unit_in_weather("大海", unit):
                continue
            gain = 20.0 if _hero_family_attribute(battle, unit, "水") else -7.0
            value += gain if unit.player_id == actor.player_id else -gain
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        battle.add_field_effect(SimpleGlobalWeatherEffect("大海", duration=3, marker="海"),
                                source=actor)
        battle.log_public_event(f"{actor.name} 的深海宝玉添加了全场大海。", source=actor)


class GrandWhirlpoolSkill(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("grand_whirlpool", "大漩涡",
                         "每本人轮一次；大海中其他单位向本体移动1格，位移后本体周围双方其他单位各受当前攻技能伤。",
                         max_uses_per_turn=1, target_mode="self")

    @staticmethod
    def _sea_units(battle: Battle, actor: Unit) -> list[Unit]:
        return [unit for unit in battle.effect_units(battle.all_units(), ignore=actor)
                if _present(unit)
                and battle.unit_in_weather("大海", unit)]

    @staticmethod
    def _nearby(battle: Battle, actor: Unit) -> list[Unit]:
        body = set(battle.unit_cells(actor))
        ring = [cell for cell in square_around_cells(battle, body, 1) if cell not in body]
        return [unit for unit in battle.effect_units_at_cells(ring, ignore=actor) if _present(unit)]

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units([*self._sea_units(battle, actor), *self._nearby(battle, actor)])

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": [cell.to_dict() for cell in battle.unit_cells(actor)],
                "target_unit_ids": [unit.unit_id for unit in self.get_target_units_for_payload(battle, actor, {})],
                "secondary_cells": [], "requires_target": False}

    @staticmethod
    def _destination(battle: Battle, actor: Unit, target: Unit) -> Position | None:
        if not _present(target):
            return None
        body = battle.unit_cells(actor)
        def distance(position: Position) -> int:
            return min(max(abs(a.x - b.x), abs(a.y - b.y))
                       for a in body for b in battle.unit_cells_at(target, position))
        current = distance(target.position)
        candidates = [cell for cell in battle.neighbors(target.position)
                      if distance(cell) < current and battle.can_place_unit(target, cell, mover=target)]
        def squared_gap(position: Position) -> int:
            return min((a.x - b.x) ** 2 + (a.y - b.y) ** 2
                       for a in body for b in battle.unit_cells_at(target, position))
        return min(candidates, key=lambda cell: (
            distance(cell), squared_gap(cell), cell.y, cell.x)) if candidates else None

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code}]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        score = -24.0
        for unit in self._nearby(battle, actor):
            if not unit.magic_immunity and not unit.total_shields():
                score += (75.0 if unit.player_id != actor.player_id else -85.0)
        for unit in self._sea_units(battle, actor):
            if self._destination(battle, actor, unit) is not None:
                score += 12.0 if unit.player_id != actor.player_id else -12.0
        return score

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_effective_enemy_impact(self, battle: Battle, actor: Unit,
                                  payload: dict[str, Any], targets: list[Unit] | None = None,
                                  shared: Any = None, action: dict[str, Any] | None = None) -> bool:
        return self.ai_payload_value(battle, actor, payload) > 0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        sea_units = sorted(self._sea_units(battle, actor),
                           key=lambda unit: (battle.distance_between_units(actor, unit), unit.unit_id))
        for target in sea_units:
            checked = battle.validate_target(actor, target, action_name=self.name,
                                             is_skill=True,
                                             is_hostile=target.player_id != actor.player_id)
            if checked.cancelled:
                continue
            recipient = checked.target
            destination = self._destination(battle, actor, recipient)
            if destination is None:
                continue
            try:
                battle.move_unit(recipient, destination, via_skill=True, forced=True,
                                 max_distance=1, tags={self.code})
                battle.record_skill_effect(recipient)
            except ActionError:
                continue
        for target in self._nearby(battle, actor):
            _queue_sea_hit(battle, actor, target, code=self.code, name=self.name)


class PoseidonWaveSkill(WaterMageWaveSkill):
    """One selected full 5×5 wave, with sea-only piercing for non-water units."""

    ai_area_bonus_codes = frozenset({"poseidon_wave"})

    def __init__(self) -> None:
        super().__init__()
        self.code = "poseidon_wave"
        self.name = "波塞冬之浪"
        self.description = "费1魔；在当前范内选完整5×5区域造成技能伤。在大海中对非水属性武将及其单位破魔。"
        self.mana_cost = 1.0
        self.max_uses_per_turn = None

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        return [cells for cells in remote_rectangle_patterns(battle, actor, 5, 5)
                if len(cells) == 25]

    def _pierces(self, battle: Battle, actor: Unit, target: Unit) -> bool:
        return battle.unit_in_weather("大海", actor) and not _hero_family_attribute(battle, target, "水")

    def ignores_shield_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any]) -> bool:
        # Piercing is recipient-specific. The declaration's global flag would
        # incorrectly make a shielded water ally lose its automatic block.
        return False

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        metadata = super().queued_payload_metadata(battle, actor, payload)
        cells = self.chosen_cells(battle, actor, payload)
        metadata["piercing_target_unit_ids"] = [
            target.unit_id for target in battle.effect_units_at_cells(cells, ignore=actor)
            if self._pierces(battle, actor, target)]
        return metadata

    def ai_ignores_shield_for_target(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any], target: Unit) -> bool:
        return self._pierces(battle, actor, target)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = (battle.payload_positions(payload, "declared_area_cells")
                 if "declared_area_cells" in payload else self.chosen_cells(battle, actor, payload))
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            battle.resolve_damage(DamageContext(
                source=actor, target=target, attack_power=actor.stat("attack"),
                is_skill=True, action_name=self.name,
                ignore_shield=self._pierces(battle, actor, target),
                area_cell_hits=battle.unit_hit_count_for_cells(target, cells),
                tags={"skill", self.code},
            ))

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, TypeError, ValueError):
            return -1000.0
        value = -18.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            blocked = (target.magic_immunity or
                       (target.total_shields() and not self._pierces(battle, actor, target)))
            if blocked:
                continue
            damage = min(target.current_hp, battle.damage_rule.calculate_damage(
                actor.stat("attack"), target.stat("defense")))
            value += damage * (115.0 if target.player_id != actor.player_id else -135.0)
            if self._pierces(battle, actor, target) and target.total_shields():
                value += 22.0 if target.player_id != actor.player_id else -24.0
        return value


class SeaDragonSpeedTrait(Trait):
    """Sea speed and one chainable hit per distinct crossed unit."""

    def __init__(self) -> None:
        super().__init__("海中三倍速", "在大海中速×3；穿过双方其他单位时，各受一次当前攻技能伤。")

    def modify_stat(self, stat_name: str, value: float) -> float:
        owner = self.owner
        reference = getattr(owner, "_battle_ref", None)
        battle = reference() if reference is not None else None
        if (stat_name == "speed" and owner is not None and battle is not None
                and not owner.innate_traits_suppressed()
                and battle.unit_in_weather("大海", owner)):
            return value * 3
        return value

    def on_unit_moved(self, battle: Battle, ctx: MoveContext) -> None:
        owner = self.owner
        if (owner is None or ctx.unit.unit_id != owner.unit_id
                or owner.innate_traits_suppressed() or not _present(owner)):
            return
        seen: set[str] = set()
        for target, entered_cell in battle.path_crossing_events(owner, ctx.path):
            if (target.unit_id in seen or not _present(target)
                    or not battle.cell_has_weather("大海", entered_cell)):
                continue
            seen.add(target.unit_id)
            _queue_sea_hit(battle, owner, target, code="sea_dragon_crossing", name="海中穿人")


class SeaDragonDeathTrait(Trait):
    def __init__(self) -> None:
        super().__init__("深海遗怒", "破坏后，大海中的非水属性武将各受一次此单位当前攻技能伤。")

    def on_unit_destroyed(self, battle: Battle, destroyed_unit: Unit) -> None:
        owner = self.owner
        if owner is None or destroyed_unit.unit_id != owner.unit_id:
            return
        for target in battle.effect_units(battle.all_units()):
            if (not isinstance(target, HeroUnit) or target.is_summon or target.is_clone
                    or not _present(target) or not battle.unit_in_weather("大海", target)
                    or _hero_family_attribute(battle, target, "水")):
                continue
            _queue_sea_hit(battle, owner, target, code="sea_dragon_death",
                           name="深海遗怒", after_death=True)
