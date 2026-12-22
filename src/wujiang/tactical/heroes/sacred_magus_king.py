"""R169 神圣魔导王: a mounted mana engine and source-owned ice terrain."""

from __future__ import annotations

from typing import Any

from wujiang.tactical.engine.core import (
    ActionError, Battle, BattleFieldEffect, DamageContext, HeroUnit, Position, Skill, Stats,
    Trait, Unit,
)
from wujiang.tactical.heroes.base import AbstractHero
from wujiang.tactical.heroes.common import (
    is_mana_drain_immune, match_payload_pattern, pattern_selection_preview, payload_position,
    positions_to_dict,
)
from wujiang.tactical.heroes.grand_magus_astrasa import AstrasaDivineBlastSkill
from wujiang.tactical.heroes.magus_cleric import MagusBlinkSkill
from wujiang.tactical.prediction import reaction_probe_active


def _present(unit: Unit | None) -> bool:
    return bool(unit is not None and unit.alive and not unit.banished and unit.position is not None)


class MagusBeastRideTrait(Trait):
    def __init__(self) -> None:
        super().__init__("魔导兽乘骑", "名字含魔导的友方单格武将可与此兽重合乘骑。")

    def can_be_mounted_by(self, battle: Battle, mount: Unit, rider: Unit) -> bool:
        return (mount is self.owner and _present(mount) and _present(rider)
                and isinstance(rider, HeroUnit) and not rider.is_summon and not rider.is_clone
                and mount.player_id == rider.player_id and "魔导" in rider.name
                and len(battle.unit_cells(rider)) == 1
                and battle.rider_for(mount) in (None, rider))


class MagusBeastDrainTrait(Trait):
    def __init__(self) -> None:
        super().__init__("攻击吸魔归主", "普攻实际造成伤害时吸目标1魔，所得交给召唤者。")

    def on_after_damage(self, battle: Battle, ctx: DamageContext) -> None:
        beast = self.owner
        if (beast is None or ctx.source is not beast or ctx.is_skill
                or "attack" not in ctx.tags or ctx.cancelled or ctx.actual_damage <= 0
                or ctx.target.player_id == beast.player_id
                or is_mana_drain_immune(ctx.target)):
            return
        source = battle.units.get(beast.summoner_id or "")
        if not _present(source):
            return
        taken = ctx.target.drain_mana(1)
        if taken > 0:
            gained = source.gain_mana(taken)
            battle.log_public_event(
                f"{beast.name} 从 {ctx.target.name} 吸取 {taken:g} 魔，{source.name} 获得 {gained:g} 魔。",
                source=beast, target=ctx.target)


class MagusBeast(AbstractHero):
    hero_code = "sacred_magus_beast"
    hero_name = "魔导兽"
    role = "坐骑"
    attribute = "暗"
    race = "召唤物"
    level = 1
    base_stats = Stats(attack=4, defense=4, speed=4, attack_range=2, mana=0)
    raw_skill_text = ""
    raw_trait_text = "可被名字中带有魔导的武将乘骑；攻击吸魔归召唤者。"

    def __init__(self, player_id: int) -> None:
        super().__init__(player_id, is_summon=True)
        self.is_mount = True
        self.can_act_on_entry_turn = True

    def build_skills(self) -> list[Skill]:
        return []

    def build_traits(self) -> list[Trait]:
        return [MagusBeastRideTrait(), MagusBeastDrainTrait()]


class MagusBeastSkill(Skill):
    public_summon_type = MagusBeast
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True

    @property
    def requires_damage_choice(self) -> bool:
        owner = self.owner
        battle_ref = getattr(owner, "_battle_ref", None) if owner is not None else None
        battle = battle_ref() if callable(battle_ref) else None
        if battle is None or not _present(owner):
            return False
        return sum(isinstance(unit, MagusBeast) and unit.summoner_id == owner.unit_id
                   and _present(unit) for unit in battle.player_units(owner.player_id)) > 1

    def __init__(self) -> None:
        super().__init__("magic_beast", "魔导兽",
                         "费1.5魔；每隔2本人轮可免费一次。外邻召可当轮行动的魔导兽。",
                         mana_cost=1.5, target_mode="cell")
        self.owner_turn_index = 0
        self.next_free_turn_index = 1

    def on_owner_turn_start(self, battle: Battle) -> None:
        super().on_owner_turn_start(battle)
        self.owner_turn_index += 1

    def base_mana_cost_for_payload(self, battle: Battle, actor: Unit,
                                   payload: dict[str, Any] | None = None) -> float:
        return 0.0 if self.owner_turn_index >= self.next_free_turn_index else 1.5

    def prepay_resources(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any] | None = None) -> None:
        free = self.owner_turn_index >= self.next_free_turn_index
        super().prepay_resources(battle, actor, payload)
        if free:
            self.next_free_turn_index = self.owner_turn_index + 2

    def destinations(self, battle: Battle, actor: Unit) -> list[Position]:
        if not _present(actor):
            return []
        body = set(battle.unit_cells(actor))
        probe = MagusBeast(actor.player_id)
        probe.summoner_id = actor.unit_id
        cells = {Position(origin.x + dx, origin.y + dy) for origin in body
                 for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                 if dx or dy}
        return sorted((cell for cell in cells - body if battle.can_place_unit(probe, cell)),
                      key=lambda cell: (cell.y, cell.x))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        cells = self.destinations(battle, actor)
        if not cells:
            return False, "魔导兽没有合法落格。"
        if payload is not None and ("x" in payload or "y" in payload):
            try:
                if Position(int(payload["x"]), int(payload["y"])) not in cells:
                    return False, "魔导兽落格不合法。"
            except (ValueError, TypeError, KeyError):
                return False, "魔导兽落格不合法。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        return {"cells": positions_to_dict(self.destinations(battle, actor)),
                "target_unit_ids": [], "secondary_cells": [], "requires_target": True}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        cell = Position(int(payload["x"]), int(payload["y"]))
        if cell not in self.destinations(battle, actor):
            raise ActionError("魔导兽落格不合法。")
        return [cell]

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "x": cell.x, "y": cell.y} for cell in self.destinations(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cell = self.get_target_cells_for_payload(battle, actor, payload)[0]
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        beasts = [unit for unit in battle.player_units(actor.player_id)
                  if isinstance(unit, MagusBeast) and unit.summoner_id == actor.unit_id
                  and _present(unit)]
        nearest = min((battle.unit_distance_to_cell(enemy, cell)
                       for enemy in battle.enemy_units(actor.player_id) if _present(enemy)), default=8)
        return (48.0 + max(0, 5 - nearest) * 7.0 - len(beasts) * 30.0
                - self.mana_cost_for_payload(battle, actor, payload) * 12.0)

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cell = Position(int(payload["x"]), int(payload["y"]))
        if cell not in self.destinations(battle, actor):
            battle.log_public_event(f"{actor.name} 的魔导兽落格失效。", source=actor)
            return
        beast = MagusBeast(actor.player_id)
        battle.summon_unit(beast, cell, summoner=actor)
        beast.turn_ready = True
        battle.log_public_event(f"{actor.name} 在 ({cell.x},{cell.y}) 召唤魔导兽。",
                                source=actor, target=beast)

    def on_any_turn_start(self, battle: Battle, active_unit: Unit) -> None:
        owner = self.owner
        if active_unit is not owner or not _present(owner):
            return
        beasts = [unit for unit in battle.player_units(owner.player_id)
                  if isinstance(unit, MagusBeast) and unit.summoner_id == owner.unit_id
                  and _present(unit)]
        if len(beasts) <= 1:
            return
        options = [unit.unit_id for unit in beasts]
        chosen = battle.optional_position_choice(
            owner, options, action_name="魔导兽：选择保留一只",
            kind="required_unit_selection",
            choice_context={"option_labels": {unit.unit_id: unit.name for unit in beasts}})
        if chosen not in options:
            raise ActionError("请选择一只魔导兽保留。")
        for beast in beasts:
            if beast.unit_id != chosen:
                beast.alive = False
                battle.remove_unit(beast)
                battle.log_public_event(f"{beast.name} 未被保留而消失。", source=owner, target=beast)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if (actor is not self.owner or prompt.get("kind") != "required_unit_selection"
                or prompt.get("action_name") != "魔导兽：选择保留一只"):
            return None
        beast = battle.units.get(choice)
        if not isinstance(beast, MagusBeast) or beast.summoner_id != actor.unit_id:
            return -1000.0
        mounted = battle.rider_for(beast) is not None
        return beast.current_hp * 20.0 + (80.0 if mounted else 0.0)


class SacredBlink(MagusBlinkSkill):
    is_ultimate = True

    def __init__(self) -> None:
        super().__init__()
        self.code = "sacred_blink"
        self.description = "本场一次，瞬移到全场任意完整合法落格。"
        self.cooldown_turns = 0
        self.max_uses_per_battle = 1

    def landing_is_available(self, battle: Battle, actor: Unit, destination: Position) -> bool:
        # This Blink uses the unrestricted parent geometry for all destinations.
        return (actor.position is not None and not actor.cannot_move
                and not getattr(actor, "standable_terrain", False)
                and battle.in_bounds(destination) and destination != actor.position
                and battle.terrain_step_allowed(actor, actor.position, destination)
                and battle.can_place_unit(actor, destination, ignore=actor, mover=actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        if payload and any(key in payload for key in ("x", "y", "cells")):
            try:
                destination = payload_position(payload)
            except (ActionError, ValueError, TypeError, KeyError):
                pass
            else:
                if self.landing_is_available(battle, actor, destination):
                    return Skill.can_use(self, battle, actor, payload)
        return super().can_use(battle, actor, payload)


class MagicAttraction(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False

    def __init__(self) -> None:
        super().__init__("magic_attraction", "魔力召引",
                         "每本人轮一次，公开投六面骰，恢复等量魔力。",
                         max_uses_per_turn=1, target_mode="self")

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        return (True, "") if actor.current_mana < actor.stat("mana") else (False, "魔力已满。")

    def ai_payload_value(self, battle: Battle, actor: Unit,
                         payload: dict[str, Any]) -> float:
        missing = max(0.0, actor.stat("mana") - actor.current_mana)
        expected = sum(min(missing, face) for face in range(1, 7)) / 6.0
        return expected * 26.0 - 9.0

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        rolled = battle.roll_die(6, action_name="魔力召引", beneficiary_player_id=actor.player_id)
        gained = actor.gain_mana(rolled)
        battle.log_public_event(f"{actor.name} 魔力召引掷出 {rolled}，恢复 {gained:g} 魔。", source=actor)


class MagusIceWall(BattleFieldEffect):
    is_terrain = True

    def __init__(self, owner_id: str, cells: list[Position]) -> None:
        super().__init__("冰墙", "除制造者及其召唤物外不可穿过或停留的地形。")
        self.owner_id = owner_id
        self.cells = frozenset(cells)

    def affected_cells(self, battle: Battle) -> list[Position]:
        return sorted(self.cells, key=lambda cell: (cell.y, cell.x))

    def board_marker(self, battle: Battle) -> str:
        return "冰"

    def allows_unit_position(self, battle: Battle, unit: Unit, position: Position) -> bool:
        occupied = any(cell in self.cells for cell in battle.unit_cells_at(unit, position))
        return not occupied or unit.unit_id == self.owner_id or unit.summoner_id == self.owner_id

    def blocks_normal_terrain_step(self, battle: Battle, unit: Unit,
                                   start: Position, end: Position) -> bool:
        if unit.unit_id == self.owner_id or unit.summoner_id == self.owner_id:
            return False
        return any(cell in self.cells for cell in battle.unit_cells_at(unit, end))

    def to_public_dict(self, battle: Battle) -> dict[str, Any]:
        data = super().to_public_dict(battle)
        data["source_unit_id"] = self.owner_id
        return data


class MagusIceWallPassTrait(Trait):
    def __init__(self) -> None:
        super().__init__("冰墙通行", "本人及本人召唤物能穿过并停留于本人制造的冰墙。")


class SummonIceWall(Skill):
    ai_payload_value_owned = True
    ai_enemy_impact_requirement = False
    ai_optional_choice_owned = True
    is_displacement_skill = True
    requires_choice_replay_when_used = True

    def __init__(self) -> None:
        super().__init__("ice_wall_summon", "召唤冰墙",
                         "每本人轮一次，横竖直线五格按当前攻造成技能伤；空格造冰墙，随后可瞬移到新增墙格。",
                         max_uses_per_turn=1, target_mode="cell")

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        if not _present(actor):
            return []
        result: list[list[Position]] = []
        body = set(battle.unit_cells(actor))
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            origins = [cell for cell in body if Position(cell.x + dx, cell.y + dy) not in body]
            for origin in origins:
                cells = [Position(origin.x + dx * step, origin.y + dy * step)
                         for step in range(1, 6)]
                if all(battle.in_bounds(cell) for cell in cells) and cells not in result:
                    result.append(cells)
        return result

    def chosen_cells(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> list[Position]:
        return match_payload_pattern(payload, self.patterns(battle, actor))

    def can_use(self, battle: Battle, actor: Unit,
                payload: dict[str, Any] | None = None) -> tuple[bool, str]:
        ok, reason = super().can_use(battle, actor, payload)
        if not ok:
            return ok, reason
        if not self.patterns(battle, actor):
            return False, "没有完整合法的五格冰墙方向。"
        if payload and "cells" in payload:
            try:
                self.chosen_cells(battle, actor, payload)
            except (ActionError, ValueError, TypeError, KeyError):
                return False, "请选择完整的五格冰墙方向。"
        return True, ""

    def preview(self, battle: Battle, actor: Unit) -> dict[str, Any]:
        data = pattern_selection_preview(self.patterns(battle, actor))
        cells = [Position(int(c["x"]), int(c["y"])) for c in data["cells"]]
        data.update({"target_unit_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells, ignore=actor)],
                     "secondary_cells": [], "requires_target": True})
        return data

    def queued_payload_metadata(self, battle: Battle, actor: Unit,
                                payload: dict[str, Any]) -> dict[str, Any]:
        cells = self.chosen_cells(battle, actor, payload)
        return {"declared_ice_cells": positions_to_dict(cells),
                "declared_ice_target_ids": [unit.unit_id for unit in battle.effect_units_at_cells(cells, ignore=actor)]}

    def get_target_cells_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Position]:
        return self.chosen_cells(battle, actor, payload)

    def get_target_units_for_payload(self, battle: Battle, actor: Unit,
                                     payload: dict[str, Any]) -> list[Unit]:
        return battle.effect_units_at_cells(self.chosen_cells(battle, actor, payload), ignore=actor)

    def ai_payload_candidates(self, battle: Battle, actor: Unit,
                              action: dict[str, Any]) -> list[dict[str, Any]]:
        return [{"type": "skill", "unit_id": actor.unit_id, "skill_code": self.code,
                 "cells": positions_to_dict(cells)} for cells in self.patterns(battle, actor)]

    def ai_candidate_payloads(self, context: Any) -> list[dict[str, Any]]:
        return self.ai_payload_candidates(context.battle, context.actor, context.action)

    def ai_payload_value(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> float:
        try:
            cells = self.chosen_cells(battle, actor, payload)
        except (ActionError, ValueError, TypeError, KeyError):
            return -1000.0
        value = 3.0
        for target in battle.effect_units_at_cells(cells, ignore=actor):
            if target.magic_immunity:
                continue
            damage = battle.damage_rule.calculate_damage(actor.stat("attack"), target.stat("defense"))
            impact = min(target.current_hp, damage) * 70.0 + (25.0 if damage >= target.current_hp else 0.0)
            value += impact if target.player_id != actor.player_id else -impact * 1.5
        value += sum(5.0 for cell in cells if not battle.units_at(cell))
        return value

    def ai_priority_score(self, context: Any) -> float:
        return self.ai_payload_value(context.battle, context.actor, context.payload)

    def ai_optional_choice_score(self, battle: Battle, actor: Unit,
                                 prompt: dict[str, Any], choice: str) -> float | None:
        if actor is not self.owner or prompt.get("kind") != "optional_placement" or prompt.get("action_name") != "冰墙瞬移":
            return None
        try:
            x, y = (int(part) for part in choice.split(",", 1))
        except (ValueError, TypeError):
            return -1000.0
        cell = Position(x, y)
        current = actor.position
        if current is None:
            return -1000.0
        enemies = [unit for unit in battle.enemy_units(actor.player_id) if _present(unit)]
        old = min((battle.unit_distance_to_cell(unit, current) for unit in enemies), default=0)
        new = min((battle.unit_distance_to_cell(unit, cell) for unit in enemies), default=0)
        return (old - new) * 10.0 - 4.0

    def execute(self, battle: Battle, actor: Unit, payload: dict[str, Any]) -> None:
        cells = (battle.payload_positions(payload, "declared_ice_cells")
                 if "declared_ice_cells" in payload else self.chosen_cells(battle, actor, payload))
        targets = battle.effect_units_at_cells(cells, ignore=actor)
        if "declared_ice_target_ids" in payload:
            declared = set(payload["declared_ice_target_ids"])
            targets = [unit for unit in targets if unit.unit_id in declared]
        for unit in targets:
            battle.resolve_damage(DamageContext(
                source=actor, target=unit, attack_power=actor.stat("attack"),
                is_skill=True, action_name=self.name,
                area_cell_hits=battle.unit_hit_count_for_cells(unit, cells),
                tags={"skill", self.code}))
        empty = [cell for cell in cells if not battle.units_at(cell)]
        if not empty:
            return
        wall = MagusIceWall(actor.unit_id, empty)
        battle.add_field_effect(wall, source=actor)
        battle.log_public_event(f"{actor.name} 在 {len(empty)} 格造出冰墙。", source=actor)
        # The later caster-only choice does not affect who can react to the damage.
        if reaction_probe_active():
            return
        mover = battle.mounted_unit_for(actor) or actor
        options = [cell for cell in empty if cell != mover.position
                   and battle.can_place_unit(mover, cell, ignore=mover, mover=mover)]
        if not options:
            return
        lookup = {f"{cell.x},{cell.y}": cell for cell in options}
        chosen = battle.optional_position_choice(
            actor, list(lookup), action_name="冰墙瞬移", kind="optional_placement",
            choice_context={"option_labels": {key: key for key in lookup}})
        if chosen in lookup:
            try:
                battle.move_unit(mover, lookup[chosen], via_skill=True, allow_anywhere=True,
                                 max_distance=max(battle.width, battle.height), tags={self.code})
                battle.log_public_event(f"{actor.name} 借冰墙瞬移到 {chosen}。", source=actor)
            except ActionError:
                battle.log_public_event(f"{actor.name} 的冰墙瞬移落格失效。", source=actor)


class DimensionBurst(AstrasaDivineBlastSkill):
    def __init__(self) -> None:
        super().__init__()
        self.code = "dimension_burst"
        self.name = "次元魔爆"
        self.description = "费3魔，范内选择3×3区域，造成当前攻的破魔技能伤。"
        self.mana_cost = 3.0
        self.max_uses_per_turn = None

    def patterns(self, battle: Battle, actor: Unit) -> list[list[Position]]:
        from wujiang.tactical.heroes.mechanics.next_five_effects import remote_rectangle_patterns
        return remote_rectangle_patterns(battle, actor, 3, 3)
